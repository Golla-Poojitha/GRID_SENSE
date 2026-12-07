"""Deterministic PyTorch training loop, masked Huber/Pinball losses, and gate checks."""
import copy
import random
import time
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

from app.core import config
from app.services.evaluation import compute_metrics
from app.services.windows import FeederScaler


def seed_everything(seed: int = config.RANDOM_SEED) -> None:
    """Fix all RNG seeds for reproducible training."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False


def masked_huber_loss(
    pred: torch.Tensor,
    target: torch.Tensor,
    mask: torch.Tensor,
    delta: float = 1.0,
) -> torch.Tensor:
    """Huber loss computed strictly over observed (mask == 1) target hours."""
    loss = nn.functional.huber_loss(pred, target, reduction="none", delta=delta)
    masked = loss * mask
    return masked.sum() / mask.sum().clamp(min=1.0)


def masked_pinball_loss(
    pred: torch.Tensor,  # [B, H, Q]
    target: torch.Tensor,
    mask: torch.Tensor,
    quantiles: tuple[float, ...] = (0.1, 0.5, 0.9),
) -> torch.Tensor:
    """Quantile (pinball) loss for calibrated P10/P50/P90 uncertainty intervals."""
    total = torch.tensor(0.0, device=pred.device)
    for qi, q in enumerate(quantiles):
        err = target - pred[:, :, qi]
        q_loss = torch.maximum(q * err, (q - 1.0) * err) * mask
        total = total + q_loss.sum() / mask.sum().clamp(min=1.0)
    return total / len(quantiles)


def _to_loader(dataset: dict[str, Any], batch_size: int, shuffle: bool) -> DataLoader:
    ds = TensorDataset(
        torch.from_numpy(dataset["X_past"]),
        torch.from_numpy(dataset["X_future"]),
        torch.from_numpy(dataset["feeder_idx"]),
        torch.from_numpy(dataset["static_feats"]),
        torch.from_numpy(dataset["y_norm"]),
        torch.from_numpy(dataset["y_mask"]),
    )
    return DataLoader(ds, batch_size=batch_size, shuffle=shuffle)


@torch.no_grad()
def predict_dl(
    model: nn.Module,
    dataset: dict[str, Any],
    scaler: FeederScaler,
    device: str | torch.device = "cpu",
    batch_size: int = 512,
) -> dict[str, np.ndarray]:
    """Run batched inference and return physical kW predictions (point and optional P10/P90)."""
    if len(dataset["feeder_idx"]) == 0:
        return {"pred_kw": np.empty((0, dataset["X_future"].shape[1]), dtype=np.float32)}

    model.eval()
    model.to(device)
    loader = _to_loader(dataset, batch_size=batch_size, shuffle=False)
    preds: list[np.ndarray] = []
    for x_p, x_f, f_idx, st, _, _ in loader:
        out = model(x_p.to(device), x_f.to(device), f_idx.to(device), st.to(device))
        preds.append(out.cpu().numpy())

    raw_scaled = np.concatenate(preds, axis=0)
    feeder_ids = dataset["meta"]["feeder_id"].to_numpy()
    kw = scaler.inverse_load(feeder_ids, raw_scaled)

    if kw.ndim == 3 and kw.shape[2] == 3:
        # Enforce non-crossing quantiles cleanly at inference
        kw_sorted = np.sort(kw, axis=2)
        return {
            "pred_kw": kw_sorted[:, :, 1],
            "p10_kw": kw_sorted[:, :, 0],
            "p90_kw": kw_sorted[:, :, 2],
        }
    return {"pred_kw": kw}


def train_dl_model(
    model: nn.Module,
    train_ds: dict[str, Any],
    val_ds: dict[str, Any],
    scaler: FeederScaler,
    epochs: int = 30,
    batch_size: int = 256,
    lr: float = 1e-3,
    weight_decay: float = 1e-4,
    patience: int = 6,
    grad_clip: float = 1.0,
    seed: int = config.RANDOM_SEED,
    device: str | None = None,
) -> tuple[nn.Module, dict[str, Any]]:
    """Train a PyTorch model with Huber/Pinball loss, grad clipping, and early stopping."""
    seed_everything(seed)
    dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    model = model.to(dev)

    train_loader = _to_loader(train_ds, batch_size=batch_size, shuffle=True)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode="min", factor=0.5, patience=3)

    best_wape = float("inf")
    best_state = copy.deepcopy({k: v.cpu() for k, v in model.state_dict().items()})
    history: list[dict[str, float]] = []
    stale_epochs = 0
    t0 = time.perf_counter()

    is_quantile = getattr(model, "num_outputs", 1) == 3

    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        n_batches = 0
        for x_p, x_f, f_idx, st, y_n, y_m in train_loader:
            x_p, x_f = x_p.to(dev), x_f.to(dev)
            f_idx, st = f_idx.to(dev), st.to(dev)
            y_n, y_m = y_n.to(dev), y_m.to(dev)

            optimizer.zero_grad(set_to_none=True)
            out = model(x_p, x_f, f_idx, st)
            loss = (
                masked_pinball_loss(out, y_n, y_m)
                if is_quantile
                else masked_huber_loss(out, y_n, y_m)
            )
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), max_norm=grad_clip)
            optimizer.step()

            total_loss += float(loss.item())
            n_batches += 1

        val_out = predict_dl(model, val_ds, scaler, device=dev)
        val_metrics = compute_metrics(val_ds["y_raw"], val_out["pred_kw"], val_ds["y_mask"])
        val_wape = val_metrics["wape"]
        scheduler.step(val_wape)

        history.append(
            {
                "epoch": epoch,
                "train_loss": round(total_loss / max(n_batches, 1), 6),
                "val_wape": val_wape,
                "val_mae": val_metrics["mae"],
            }
        )

        if val_wape < best_wape - 1e-5:
            best_wape = val_wape
            best_state = copy.deepcopy({k: v.cpu() for k, v in model.state_dict().items()})
            stale_epochs = 0
        else:
            stale_epochs += 1
            if stale_epochs >= patience:
                break

    model.cpu()
    model.load_state_dict(best_state)
    model.eval()
    return model, {
        "best_val_wape": best_wape,
        "epochs_ran": len(history),
        "train_seconds": round(time.perf_counter() - t0, 2),
        "device_used": str(dev),
        "history": history,
    }


def evaluate_promotion_gate(
    champion_wape: float,
    challenger_wape: float,
    challenger_preds: np.ndarray,
    inference_latency_ms: float,
    max_latency_ms: float = 1000.0,
    min_rel_improvement: float = config.GATE_MIN_REL_IMPROVEMENT,
) -> tuple[bool, list[str]]:
    """Explicit, testable model promotion gate (never auto-promote silently)."""
    reasons: list[str] = []
    if np.isnan(challenger_preds).any() or np.isinf(challenger_preds).any():
        reasons.append("sanity_failed: non-finite predictions")
    if (challenger_preds < 0).any():
        reasons.append("sanity_failed: negative kW predictions")
    if inference_latency_ms > max_latency_ms:
        reasons.append(f"latency_budget_exceeded: {inference_latency_ms:.1f}ms > {max_latency_ms:.1f}ms")

    rel_gain = (champion_wape - challenger_wape) / max(champion_wape, 1e-9)
    if rel_gain < min_rel_improvement:
        reasons.append(
            f"insufficient_wape_gain: rel_gain={rel_gain:.4f} < {min_rel_improvement:.4f}"
        )

    return (len(reasons) == 0), reasons
