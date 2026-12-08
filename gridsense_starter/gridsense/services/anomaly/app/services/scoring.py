"""Turn the three model scores into one ranked inspection list, with reasons.

Steps: score with each model -> convert each score to a rank -> blend the ranks ->
sort -> mark the top k (inspection capacity) -> write reasons an inspector can read.
"""
import pandas as pd

from app.core import config
from app.services import models as M
from app.repositories.model_store import save_model
from app.services.features import build_features, load_feature_data

# Weight of each model in the blend. Starting values; evaluation.py tests other weights
# on the inspected meters, and the chosen ones are written here with the reason.
# Chosen in evaluation.py (time split, test Aug-Sep 2024): reference + Isolation Forest had the best
# PR-AUC (0.72) and recall@40 (0.67). The supervised model, trained on only 4 confirmed cases,
# lowered recall, so it gets weight 0 until more inspection labels exist.
BLEND_WEIGHTS = {"reference_score": 0.5, "isolation_score": 0.5, "supervised_score": 0.0}

REASON_MIN_Z = 3.0          # a feature counts as a reason when it is this far from peers
MAX_REASONS = 3
FEEDER_GAP_NOTE = 0.12      # mention the feeder when it loses more than 12 % of its energy


def blend(scores: pd.DataFrame, weights: dict = BLEND_WEIGHTS) -> pd.Series:
    """Weighted average of rank percentiles (0 = most normal, 1 = most unusual).

    Scores from different models sit on different scales (a z of 200 vs a probability of 0.9),
    so each one is first turned into its percentile rank among all meters.
    """
    total = sum(weights.values())
    combined = sum(scores[name].rank(pct=True) * w for name, w in weights.items())
    return (combined / total).rename("score")


def reason_text(feature: str, value: float, peer_median: float, z: float, category: str) -> str:
    """One readable sentence for one unusual feature."""
    up = z > 0
    if feature == "zero_streak_max":
        return f"Near zero for {int(value)} hours in a row while the feeder had power"
    if feature == "coverage":
        return f"No readings for {(1 - value):.0%} of the last 4 weeks"
    if feature == "load_factor":
        if value == 0:
            return "No usage recorded in the last 4 weeks while the feeder had power"
        return (f"Flat usage with no daily peaks (load factor {value:.2f}, peers {peer_median:.2f})" if up
                else f"Usage comes in short spikes (load factor {value:.2f}, peers {peer_median:.2f})")
    if feature == "night_day_ratio":
        return (f"Night use unusually high (night/day {value:.2f}, peers {peer_median:.2f})" if up
                else f"Night use far below peers (night/day {value:.2f}, peers {peer_median:.2f})")
    if feature == "week_change":
        return f"Usage {'rose' if up else 'fell'} {abs(value):.0%} vs the previous 4 weeks"
    if feature == "peer_z":
        return f"Uses far {'more' if up else 'less'} than similar {category} meters"
    if feature == "feeder_corr":
        return (f"Does not follow its feeder's daily pattern (correlation {value:.2f}, peers {peer_median:.2f})"
                if not up else f"Follows its feeder unusually closely ({value:.2f})")
    if feature == "temp_sensitivity":
        return ("Unusually strong reaction to temperature" if up
                else "Does not react to temperature like its peers")
    return f"{feature} far from peers"


def add_reasons(features: pd.DataFrame) -> pd.Series:
    """Up to 3 reasons per meter: its features furthest from the peer median."""
    z = M.robust_z(features)
    filled = M.fill_missing(features)
    medians = filled.groupby(features["category"]).transform("median")
    reasons = []
    for i in features.index:
        row = z.loc[i].abs().sort_values(ascending=False)
        top = [f for f in row.index if row[f] >= REASON_MIN_Z][:MAX_REASONS] or [row.index[0]]
        texts = [reason_text(f, filled.at[i, f], medians.at[i, f], z.at[i, f], features.at[i, "category"])
                 for f in top]
        gap = features.at[i, "energy_balance_gap"]
        if pd.notna(gap) and gap >= FEEDER_GAP_NOTE:
            texts.append(f"Feeder {features.at[i, 'feeder_id']} loses {gap:.0%} of its energy")
        reasons.append(texts)
    return pd.Series(reasons, index=features.index, name="reasons")


def score_meters(features: pd.DataFrame, supervised_model) -> pd.DataFrame:
    """All three scores, the blended score, the rank and the reasons for every meter."""
    out = features[["meter_id", "feeder_id", "category"]].copy()
    out["reference_score"] = M.reference_scores(features)
    out["isolation_score"] = M.isolation_scores(features)
    out["supervised_score"] = M.supervised_scores(supervised_model, features)
    out["score"] = blend(out)
    out["reasons"] = add_reasons(features)
    out = out.sort_values("score", ascending=False).reset_index(drop=True)
    out["rank"] = out.index + 1
    out["flagged"] = out["rank"] <= config.INSPECTION_CAPACITY
    return out


def run_scoring_job(as_of: pd.Timestamp | None = None, promote: bool = False) -> pd.DataFrame:
    """The scheduled job: features -> train supervised model -> score -> save anomaly_scores."""
    from app.repositories.labels_repo import load_all_labels

    data = load_feature_data()
    if as_of is None:   # score at the end of the data (the demo clock), not at today's date
        as_of = data["meter_readings"]["ts_start"].max() + pd.Timedelta(hours=1)

    labels = load_all_labels()
    inspected = pd.to_datetime(labels["inspected_on"].astype(str), format="mixed", errors="coerce").dt.normalize()
    if inspected.dt.tz is None:
        inspected = inspected.dt.tz_localize(config.LOCAL_TZ)
    labels = labels[inspected.dt.tz_convert("UTC") < as_of]   # no future labels
    train = M.training_table(data, labels, build_features)
    model = M.fit_supervised(train)
    save_model(model, {
        "as_of": as_of,
        "scoring_features": M.SCORING_FEATURES,
        "blend_weights": BLEND_WEIGHTS,
        "inspection_capacity": config.INSPECTION_CAPACITY,
        "training_inspections": len(train),
        "training_confirmed": int(train["label"].sum()),
    }, make_champion=promote)

    feature_table = build_features(data, as_of)
    scored = score_meters(feature_table, model)
    run_id = f"{config.MODEL_VERSION}-{as_of:%Y%m%dT%H%M}"     # same input -> same run_id -> re-run overwrites
    scored.insert(0, "run_id", run_id)
    scored["model_version"] = config.MODEL_VERSION
    scored["scored_at"] = pd.Timestamp.now(tz="UTC")

    config.CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    scored.to_parquet(config.CLEAN_DIR / "anomaly_scores.parquet", index=False)
    feature_table.to_parquet(config.CLEAN_DIR / "anomaly_features.parquet", index=False)
    return scored


if __name__ == "__main__":
    result = run_scoring_job()
    pd.set_option("display.width", 200)
    pd.set_option("display.max_colwidth", 120)
    print(result[["rank", "meter_id", "feeder_id", "category", "score", "reasons"]].head(15).to_string(index=False))
    print(f"\nrun_id {result['run_id'].iloc[0]} · {int(result['flagged'].sum())} meters flagged for inspection")
