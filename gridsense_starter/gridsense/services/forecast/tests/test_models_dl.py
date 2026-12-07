"""PyTorch architecture shape, determinism, and training sanity tests."""
import pytest

torch = pytest.importorskip("torch")

from app.services.features import build_hourly_panel
from app.services.models_dl import build_dl_model
from app.services.training import evaluate_promotion_gate, predict_dl, train_dl_model
from app.services.windows import FUTURE_BASE_FEATURE_NAMES, PAST_FEATURE_NAMES, FeederScaler, build_supervised_windows


@pytest.mark.parametrize(
    "cfg",
    [
        {"architecture": "gru", "rnn_type": "gru", "residual_skip": False, "hidden_size": 16, "num_layers": 1, "dropout": 0.0, "emb_dim": 4, "static_dim": 1, "num_feeders": 2, "context_hours": 168, "horizon_hours": 24, "past_dim": len(PAST_FEATURE_NAMES), "future_dim": len(FUTURE_BASE_FEATURE_NAMES)},
        {"architecture": "residual_skip_gru", "rnn_type": "gru", "residual_skip": True, "hidden_size": 16, "num_layers": 1, "dropout": 0.0, "emb_dim": 4, "static_dim": 1, "num_feeders": 2, "context_hours": 168, "horizon_hours": 24, "past_dim": len(PAST_FEATURE_NAMES), "future_dim": len(FUTURE_BASE_FEATURE_NAMES)},
        {"architecture": "lstm", "rnn_type": "lstm", "residual_skip": False, "hidden_size": 16, "num_layers": 1, "dropout": 0.0, "emb_dim": 4, "static_dim": 1, "num_feeders": 2, "context_hours": 168, "horizon_hours": 24, "past_dim": len(PAST_FEATURE_NAMES), "future_dim": len(FUTURE_BASE_FEATURE_NAMES)},
        {"architecture": "tcn", "channels": 16, "dilations": [1, 2], "kernel_size": 3, "dropout": 0.0, "emb_dim": 4, "static_dim": 1, "num_feeders": 2, "past_dim": len(PAST_FEATURE_NAMES), "future_dim": len(FUTURE_BASE_FEATURE_NAMES)},
    ],
)
def test_dl_models_train_and_predict_cleanly(synthetic_tables, cfg):
    panel = build_hourly_panel(**synthetic_tables)
    scaler = FeederScaler.fit(panel)
    scaled = scaler.transform_panel(panel)
    ds = build_supervised_windows(scaled, scaler, weather_mode="none", stride=12)

    model = build_dl_model(cfg)
    trained, info = train_dl_model(model, ds, ds, scaler, epochs=2, batch_size=16, device="cpu")
    out = predict_dl(trained, ds, scaler, device="cpu")

    assert out["pred_kw"].shape == (len(ds["feeder_idx"]), 24)
    assert (out["pred_kw"] >= 0).all()
    assert info["epochs_ran"] == 2

    passed, reasons = evaluate_promotion_gate(0.20, 0.15, out["pred_kw"], inference_latency_ms=10.0)
    assert passed and reasons == []
