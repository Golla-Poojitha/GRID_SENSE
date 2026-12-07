"""PyTorch sequence architectures for feeder load forecasting (zero FastAPI imports)."""
from typing import Any

import torch
import torch.nn as nn


class HorizonDecoder(nn.Module):
    """Condition each forecast hour h in 1..H on encoder context, feeder embedding, and future covariates."""

    def __init__(
        self,
        context_dim: int,
        future_dim: int,
        emb_dim: int,
        static_dim: int,
        hidden_dim: int = 64,
        dropout: float = 0.2,
        num_outputs: int = 1,
    ) -> None:
        super().__init__()
        in_dim = context_dim + emb_dim + static_dim + future_dim
        self.net = nn.Sequential(
            nn.Linear(in_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.GELU(),
            nn.Linear(hidden_dim // 2, num_outputs),
        )
        self.num_outputs = num_outputs

    def forward(
        self,
        enc_state: torch.Tensor,     # [B, context_dim]
        feeder_emb: torch.Tensor,    # [B, emb_dim]
        static_feats: torch.Tensor,  # [B, static_dim]
        x_future: torch.Tensor,      # [B, H, future_dim]
    ) -> torch.Tensor:
        horizon = x_future.size(1)
        ctx = torch.cat([enc_state, feeder_emb, static_feats], dim=-1)
        ctx_exp = ctx.unsqueeze(1).expand(-1, horizon, -1)
        dec_in = torch.cat([ctx_exp, x_future], dim=-1)
        out = self.net(dec_in)  # [B, H, num_outputs]
        return out.squeeze(-1) if self.num_outputs == 1 else out


class GlobalRNNForecaster(nn.Module):
    """Global GRU or LSTM encoder with feeder embedding and future-conditioned 24h direct decoder."""

    def __init__(
        self,
        past_dim: int,
        future_dim: int,
        num_feeders: int = 12,
        static_dim: int = 1,
        emb_dim: int = 8,
        hidden_size: int = 64,
        num_layers: int = 2,
        dropout: float = 0.2,
        rnn_type: str = "gru",
        residual_skip: bool = False,
        context_hours: int = 168,
        horizon_hours: int = 24,
        num_outputs: int = 1,
    ) -> None:
        super().__init__()
        self._cfg = {
            "architecture": f"{'residual_skip_' if residual_skip else ''}{rnn_type}",
            "past_dim": past_dim,
            "future_dim": future_dim,
            "num_feeders": num_feeders,
            "static_dim": static_dim,
            "emb_dim": emb_dim,
            "hidden_size": hidden_size,
            "num_layers": num_layers,
            "dropout": dropout,
            "rnn_type": rnn_type,
            "residual_skip": residual_skip,
            "context_hours": context_hours,
            "horizon_hours": horizon_hours,
            "num_outputs": num_outputs,
        }
        self.rnn_type = rnn_type.lower()
        self.num_layers = num_layers
        self.hidden_size = hidden_size
        self.residual_skip = residual_skip
        self.num_outputs = num_outputs

        self.feeder_emb = nn.Embedding(num_feeders, emb_dim)
        self.init_h = nn.Linear(emb_dim + static_dim, num_layers * hidden_size)
        if self.rnn_type == "lstm":
            self.init_c = nn.Linear(emb_dim + static_dim, num_layers * hidden_size)

        rnn_cls = nn.LSTM if self.rnn_type == "lstm" else nn.GRU
        self.rnn = rnn_cls(
            input_size=past_dim + emb_dim,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.decoder = HorizonDecoder(
            context_dim=hidden_size,
            future_dim=future_dim,
            emb_dim=emb_dim,
            static_dim=static_dim,
            hidden_dim=hidden_size,
            dropout=dropout,
            num_outputs=num_outputs,
        )

        if self.residual_skip:
            # Direct linear highway from past normalized load [B, L] -> [B, H * num_outputs]
            self.skip = nn.Linear(context_hours, horizon_hours * num_outputs)

    def forward(
        self,
        x_past: torch.Tensor,       # [B, L, past_dim]
        x_future: torch.Tensor,     # [B, H, future_dim]
        feeder_idx: torch.Tensor,   # [B]
        static_feats: torch.Tensor, # [B, static_dim]
    ) -> torch.Tensor:
        bsz, seq_len, _ = x_past.shape
        f_emb = self.feeder_emb(feeder_idx)  # [B, emb_dim]
        cond = torch.cat([f_emb, static_feats], dim=-1)

        h0 = torch.tanh(self.init_h(cond)).view(bsz, self.num_layers, self.hidden_size).transpose(0, 1).contiguous()
        rnn_in = torch.cat([x_past, f_emb.unsqueeze(1).expand(-1, seq_len, -1)], dim=-1)

        if self.rnn_type == "lstm":
            c0 = torch.tanh(self.init_c(cond)).view(bsz, self.num_layers, self.hidden_size).transpose(0, 1).contiguous()
            _, (hn, _) = self.rnn(rnn_in, (h0, c0))
        else:
            _, hn = self.rnn(rnn_in, h0)

        enc_last = hn[-1]  # [B, hidden_size]
        out = self.decoder(enc_last, f_emb, static_feats, x_future)

        if self.residual_skip:
            # Feature 0 is load_scaled
            skip_out = self.skip(x_past[:, :, 0])
            if self.num_outputs > 1:
                skip_out = skip_out.view(bsz, x_future.size(1), self.num_outputs)
            out = out + skip_out
        return out

    def config_dict(self) -> dict[str, Any]:
        return dict(self._cfg)


class _CausalConvBlock(nn.Module):
    """Residual dilated causal 1D convolution block (no future leakage)."""

    def __init__(self, in_ch: int, out_ch: int, kernel_size: int, dilation: int, dropout: float) -> None:
        super().__init__()
        self.pad = (kernel_size - 1) * dilation
        self.conv1 = nn.Conv1d(in_ch, out_ch, kernel_size, dilation=dilation)
        self.conv2 = nn.Conv1d(out_ch, out_ch, kernel_size, dilation=dilation)
        self.norm1 = nn.GroupNorm(1, out_ch)
        self.norm2 = nn.GroupNorm(1, out_ch)
        self.act = nn.GELU()
        self.drop = nn.Dropout(dropout)
        self.downsample = nn.Conv1d(in_ch, out_ch, 1) if in_ch != out_ch else nn.Identity()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = nn.functional.pad(x, (self.pad, 0))
        h = self.drop(self.act(self.norm1(self.conv1(h))))
        h = nn.functional.pad(h, (self.pad, 0))
        h = self.drop(self.act(self.norm2(self.conv2(h))))
        return self.act(h + self.downsample(x))


class TemporalConvForecaster(nn.Module):
    """Dilated causal TCN encoder + future-conditioned horizon decoder."""

    def __init__(
        self,
        past_dim: int,
        future_dim: int,
        num_feeders: int = 12,
        static_dim: int = 1,
        emb_dim: int = 8,
        channels: int = 48,
        dilations: tuple[int, ...] = (1, 2, 4, 8),
        kernel_size: int = 3,
        dropout: float = 0.2,
        num_outputs: int = 1,
    ) -> None:
        super().__init__()
        self._cfg = {
            "architecture": "tcn",
            "past_dim": past_dim,
            "future_dim": future_dim,
            "num_feeders": num_feeders,
            "static_dim": static_dim,
            "emb_dim": emb_dim,
            "channels": channels,
            "dilations": list(dilations),
            "kernel_size": kernel_size,
            "dropout": dropout,
            "num_outputs": num_outputs,
        }
        self.feeder_emb = nn.Embedding(num_feeders, emb_dim)
        layers = []
        in_ch = past_dim + emb_dim
        for d in dilations:
            layers.append(_CausalConvBlock(in_ch, channels, kernel_size, d, dropout))
            in_ch = channels
        self.tcn = nn.Sequential(*layers)
        self.decoder = HorizonDecoder(
            context_dim=channels,
            future_dim=future_dim,
            emb_dim=emb_dim,
            static_dim=static_dim,
            hidden_dim=channels,
            dropout=dropout,
            num_outputs=num_outputs,
        )

    def forward(
        self,
        x_past: torch.Tensor,
        x_future: torch.Tensor,
        feeder_idx: torch.Tensor,
        static_feats: torch.Tensor,
    ) -> torch.Tensor:
        seq_len = x_past.size(1)
        f_emb = self.feeder_emb(feeder_idx)
        tcn_in = torch.cat([x_past, f_emb.unsqueeze(1).expand(-1, seq_len, -1)], dim=-1)
        # Conv1d expects [B, C, L]
        enc = self.tcn(tcn_in.transpose(1, 2))[:, :, -1]
        return self.decoder(enc, f_emb, static_feats, x_future)

    def config_dict(self) -> dict[str, Any]:
        return dict(self._cfg)


def build_dl_model(cfg: dict[str, Any]) -> nn.Module:
    """Instantiate a forecasting model from a serialized config dict."""
    arch = cfg["architecture"]
    if arch == "tcn":
        return TemporalConvForecaster(
            past_dim=cfg["past_dim"],
            future_dim=cfg["future_dim"],
            num_feeders=cfg["num_feeders"],
            static_dim=cfg["static_dim"],
            emb_dim=cfg["emb_dim"],
            channels=cfg["channels"],
            dilations=tuple(cfg["dilations"]),
            kernel_size=cfg["kernel_size"],
            dropout=cfg["dropout"],
            num_outputs=cfg.get("num_outputs", 1),
        )
    return GlobalRNNForecaster(
        past_dim=cfg["past_dim"],
        future_dim=cfg["future_dim"],
        num_feeders=cfg["num_feeders"],
        static_dim=cfg["static_dim"],
        emb_dim=cfg["emb_dim"],
        hidden_size=cfg["hidden_size"],
        num_layers=cfg["num_layers"],
        dropout=cfg["dropout"],
        rnn_type=cfg.get("rnn_type", "gru"),
        residual_skip=cfg.get("residual_skip", False),
        context_hours=cfg.get("context_hours", 168),
        horizon_hours=cfg.get("horizon_hours", 24),
        num_outputs=cfg.get("num_outputs", 1),
    )
