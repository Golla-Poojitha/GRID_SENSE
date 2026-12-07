from __future__ import annotations

from pathlib import Path

import pytest

from app.model_gate import promote, rollback


def _anomaly_report(**updates: object) -> dict[str, object]:
    return {
        "metric": "pr_auc",
        "direction": "higher",
        "champion_validation": 0.70,
        "candidate_validation": 0.75,
        "champion_test": 0.68,
        "candidate_test": 0.69,
        "min_relative_improvement": 0.03,
        "max_test_regression": 0.0,
        **updates,
    }


def test_promotion_requires_gate_and_approval_and_supports_rollback(tmp_path: Path) -> None:
    (tmp_path / "champion-v1").mkdir()
    (tmp_path / "candidate-v2").mkdir()
    (tmp_path / "champion.txt").write_text("champion-v1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="approved_by"):
        promote(tmp_path, "candidate-v2", "anomaly", _anomaly_report(), "")
    with pytest.raises(ValueError, match="failed"):
        promote(tmp_path, "candidate-v2", "anomaly", _anomaly_report(candidate_test=0.60), "reviewer")
    assert (tmp_path / "champion.txt").read_text(encoding="utf-8").strip() == "champion-v1"

    result = promote(tmp_path, "candidate-v2", "anomaly", _anomaly_report(), "reviewer")
    assert result["passed"] is True
    assert (tmp_path / "champion.txt").read_text(encoding="utf-8").strip() == "candidate-v2"
    assert (tmp_path / "champion.previous.txt").read_text(encoding="utf-8").strip() == "champion-v1"
    assert rollback(tmp_path) == "champion-v1"
    assert (tmp_path / "champion.txt").read_text(encoding="utf-8").strip() == "champion-v1"


def test_model_specific_metrics_are_enforced() -> None:
    with pytest.raises(ValueError, match="not approved"):
        promote(Path("unused"), "candidate", "anomaly", _anomaly_report(metric="accuracy"), "reviewer")
    with pytest.raises(ValueError, match="not approved"):
        promote(Path("unused"), "candidate", "forecast", _anomaly_report(metric="pr_auc"), "reviewer")


def test_gate_rejects_wrong_metric_direction_and_path_traversal(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="direction"):
        promote(tmp_path, "candidate-v2", "anomaly", _anomaly_report(direction="lower"), "reviewer")
    with pytest.raises(ValueError, match="within MODEL_DIR"):
        promote(tmp_path, "../outside", "anomaly", _anomaly_report(), "reviewer")
