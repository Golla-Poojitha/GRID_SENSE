"""Extraction + feeder-resolution benchmark on data/raw/complaints_labelled_examples.csv (40 labelled rows).

HELD-OUT TEST SET: we only MEASURE here. Never change prompts, keyword rules or weights to fit these rows.

Usage (from services/agent):
    python scripts/extraction_benchmark.py            -> offline stub (deterministic, no key needed)
    python scripts/extraction_benchmark.py --llm      -> real LLM (needs AGENT_LLM_API_KEY; ~40-80 calls)
Writes eval/results/extraction_<mode>.json
"""
import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from app.core import config  # noqa: E402
from app.repositories.reference_data import load_reference_data  # noqa: E402
from app.services.extraction import extract  # noqa: E402
from app.services.feeder_resolution import FeederResolver  # noqa: E402

RESULTS_DIR = Path(__file__).resolve().parents[1] / "eval" / "results"


def run(use_llm: bool, delay: float) -> dict:
    if not use_llm:
        config.AGENT_LLM_API_KEY = ""                     # force the offline stub
    elif not config.AGENT_LLM_API_KEY:
        sys.exit("--llm needs AGENT_LLM_API_KEY in gridsense/.env")
    mode = "llm" if use_llm else "stub"

    ref = load_reference_data()
    resolver = FeederResolver(ref)
    labels = pd.read_csv(config.DATA_RAW / "complaints_labelled_examples.csv")
    labels["complaint_id"] = labels["complaint_id"].str.strip().str.upper()
    rows = labels.merge(ref.complaints, on="complaint_id", how="left", suffixes=("_true", ""))

    out, t0 = [], time.perf_counter()
    for r in rows.itertuples():
        ex = extract(r.text)
        res = resolver.resolve(r.consumer_ref, r.area_text, r.text)
        pred_cat = ex.extraction.category if ex.ok else "failed"
        pred_haz = bool(ex.extraction.safety_hazard) if ex.ok else None
        out.append({
            "complaint_id": r.complaint_id, "text": r.text,
            "true_category": r.category, "pred_category": pred_cat,
            "true_hazard": bool(r.hazard), "pred_hazard": pred_haz,
            "true_feeder": r.feeder_id, "pred_feeder": res.feeder_id, "feeder_method": res.method,
            "schema_valid": ex.ok, "attempts": ex.attempts,
        })
        if use_llm and delay:
            time.sleep(delay)

    n = len(out)
    resolved = [o for o in out if o["pred_feeder"]]
    hz_true = [o for o in out if o["true_hazard"]]
    hz_pred = [o for o in out if o["pred_hazard"]]
    summary = {
        "mode": mode, "model": config.AGENT_LLM_MODEL if use_llm else "offline_stub", "rows": n,
        "schema_valid_rate": round(sum(o["schema_valid"] for o in out) / n, 3),
        "category_accuracy": round(sum(o["pred_category"] == o["true_category"] for o in out) / n, 3),
        "hazard_recall": round(sum(bool(o["pred_hazard"]) for o in hz_true) / len(hz_true), 3) if hz_true else None,
        "hazard_precision": round(sum(o["true_hazard"] for o in hz_pred) / len(hz_pred), 3) if hz_pred else None,
        "hazard_false_negatives": [o["complaint_id"] for o in hz_true if not o["pred_hazard"]],
        "feeder_resolved_rate": round(len(resolved) / n, 3),
        "feeder_accuracy_when_resolved": round(sum(o["pred_feeder"] == o["true_feeder"] for o in resolved)
                                               / len(resolved), 3) if resolved else None,
        "feeder_wrong_guesses": sum(o["pred_feeder"] != o["true_feeder"] for o in resolved),   # must be 0
        "feeder_methods": dict(Counter(o["feeder_method"] for o in out)),
        "seconds": round(time.perf_counter() - t0, 1),
    }
    confusion = Counter((o["true_category"], o["pred_category"]) for o in out if o["true_category"] != o["pred_category"])
    summary["category_errors"] = {f"{t} -> {p}": c for (t, p), c in confusion.most_common()}

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / f"extraction_{mode}.json").write_text(json.dumps({"summary": summary, "rows": out}, indent=2),
                                                        encoding="utf-8")
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--llm", action="store_true", help="use the real LLM instead of the offline stub")
    p.add_argument("--delay", type=float, default=1.0, help="seconds between LLM calls (rate limits)")
    a = p.parse_args()
    s = run(a.llm, a.delay)
    for k, v in s.items():
        print(f"{k:32}: {v}")
    print(f"\nSaved eval/results/extraction_{s['mode']}.json")
