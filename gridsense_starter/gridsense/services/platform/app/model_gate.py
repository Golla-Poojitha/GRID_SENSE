"""Explicit candidate promotion and one-step rollback utility.

Promotion requires a reviewed gate JSON and a non-empty approval identity. This
module is never called by ingestion, retraining, drift checks, or API startup.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path

ANOMALY_METRICS = {"recall_at_k", "precision_at_k", "lift_at_k", "pr_auc"}
FORECAST_METRICS = {"wape", "mae", "rmse", "skill"}


def evaluate_gate(model: str, report: dict[str, object]) -> dict[str, object]:
    metric = str(report.get("metric", ""))
    allowed = ANOMALY_METRICS if model == "anomaly" else FORECAST_METRICS if model == "forecast" else set()
    if metric not in allowed:
        raise ValueError(f"Metric {metric!r} is not approved for model {model!r}")
    required = ("champion_validation", "candidate_validation", "champion_test", "candidate_test")
    try:
        champion_val, candidate_val, champion_test, candidate_test = (float(report[key]) for key in required)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Gate report must contain finite champion and candidate validation/test metrics") from exc
    if not all(math.isfinite(value) for value in (champion_val, candidate_val, champion_test, candidate_test)):
        raise ValueError("Gate metrics must be finite numbers")
    direction = report.get("direction", "higher" if model == "anomaly" else "lower")
    if direction not in {"higher", "lower"}:
        raise ValueError("direction must be 'higher' or 'lower'")
    expected_direction = "higher" if model == "anomaly" or metric == "skill" else "lower"
    if direction != expected_direction:
        raise ValueError(f"Metric {metric!r} must use {expected_direction!r} direction")
    min_gain = float(report.get("min_relative_improvement", 0.0))
    max_test_regression = float(report.get("max_test_regression", 0.0))
    if min_gain < 0 or max_test_regression < 0:
        raise ValueError("gate tolerances must be non-negative")
    if direction == "higher":
        validation_pass = candidate_val >= champion_val * (1 + min_gain)
        test_pass = candidate_test >= champion_test * (1 - max_test_regression)
    else:
        validation_pass = candidate_val <= champion_val * (1 - min_gain)
        test_pass = candidate_test <= champion_test * (1 + max_test_regression)
    return {
        "passed": validation_pass and test_pass,
        "metric": metric,
        "direction": direction,
        "validation_passed": validation_pass,
        "test_passed": test_pass,
        "champion_validation": champion_val,
        "candidate_validation": candidate_val,
        "champion_test": champion_test,
        "candidate_test": candidate_test,
    }


def _atomic_write(path: Path, value: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(value + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _artifact_directory(model_dir: Path, version: str) -> Path:
    root = model_dir.resolve()
    candidate = (root / version).resolve()
    if not version or version in {".", ".."} or not candidate.is_relative_to(root):
        raise ValueError("Model version must name a directory within MODEL_DIR")
    return candidate


def promote(model_dir: Path, candidate: str, model: str, report: dict[str, object], approved_by: str) -> dict[str, object]:
    if not approved_by.strip():
        raise ValueError("approved_by is required for promotion")
    decision = evaluate_gate(model, report)
    if not decision["passed"]:
        raise ValueError("Candidate failed the validation/test promotion gate")
    candidate_path = _artifact_directory(model_dir, candidate)
    if not candidate_path.is_dir():
        raise FileNotFoundError(f"Candidate artifacts are missing: {candidate_path}")
    champion_path = model_dir / "champion.txt"
    previous_path = model_dir / "champion.previous.txt"
    old_champion = champion_path.read_text(encoding="utf-8").strip() if champion_path.exists() else None
    if old_champion:
        _atomic_write(previous_path, old_champion)
    _atomic_write(champion_path, candidate)
    decision.update({"model": model, "candidate": candidate, "previous_champion": old_champion, "approved_by": approved_by})
    return decision


def rollback(model_dir: Path) -> str:
    champion_path = model_dir / "champion.txt"
    previous_path = model_dir / "champion.previous.txt"
    if not previous_path.is_file():
        raise FileNotFoundError("No prior champion pointer is available for rollback")
    previous = previous_path.read_text(encoding="utf-8").strip()
    previous_artifacts = _artifact_directory(model_dir, previous)
    if not previous_artifacts.is_dir():
        raise FileNotFoundError(f"Previous champion artifacts are missing: {previous_artifacts}")
    current = champion_path.read_text(encoding="utf-8").strip() if champion_path.exists() else ""
    _atomic_write(champion_path, previous)
    _atomic_write(previous_path, current)
    return previous


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("promote", "rollback"))
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--model", choices=("anomaly", "forecast"))
    parser.add_argument("--candidate")
    parser.add_argument("--gate-json", type=Path)
    parser.add_argument("--approved-by")
    args = parser.parse_args()
    if args.action == "rollback":
        print(json.dumps({"rolled_back_to": rollback(args.model_dir)}))
        return
    if not args.model or not args.candidate or not args.gate_json or not args.approved_by:
        raise SystemExit("promote requires --model, --candidate, --gate-json and --approved-by")
    report = json.loads(args.gate_json.read_text(encoding="utf-8"))
    print(json.dumps(promote(args.model_dir, args.candidate, args.model, report, args.approved_by), indent=2))


if __name__ == "__main__":
    main()
