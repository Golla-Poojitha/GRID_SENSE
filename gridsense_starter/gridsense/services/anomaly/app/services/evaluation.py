"""Fair test of the models on inspection outcomes the models have not seen.

Split by TIME: learn from inspections Apr-Jul 2024, test on Aug-Sep 2024. No meter was
inspected twice, so the split is also by METER. Every test meter is scored with features
from BEFORE its inspection month, and ranked among all 600 meters, like the real job would.

Metrics (never accuracy):
  Recall@k     share of confirmed test meters that the ranking put in the top k of all meters
  Precision@k  among inspected test meters ranked in the top k, the share that were confirmed
  Lift@k       Precision@k / base rate (how much better than inspecting at random)
  PR-AUC       how well the score separates confirmed from not-confirmed test meters
Labels exist only for meters someone chose to inspect, so these are biased estimates.
"""
import pandas as pd
from sklearn.metrics import average_precision_score

from app.core import config
from app.services import models as M
from app.services.features import build_features, load_feature_data
from app.services.scoring import blend

TEST_FROM = "2024-08-01"     # inspections on or after this date are the test set

WEIGHT_OPTIONS = {
    "reference only": {"reference_score": 1},
    "isolation only": {"isolation_score": 1},
    "supervised only": {"supervised_score": 1},
    "ref + iso (no labels)": {"reference_score": 0.5, "isolation_score": 0.5},
    "equal thirds": {"reference_score": 1, "isolation_score": 1, "supervised_score": 1},
    "0.3 / 0.4 / 0.3 (current)": {"reference_score": 0.3, "isolation_score": 0.4, "supervised_score": 0.3},
}


def month_start(day: pd.Series) -> pd.Series:
    return day.dt.to_period("M").dt.to_timestamp().dt.tz_localize(config.LOCAL_TZ).dt.tz_convert("UTC")


def evaluate() -> pd.DataFrame:
    from app.repositories.clean_store import load_clean

    data = load_feature_data()
    labels = load_clean("inspection_labels")
    labels = labels[labels["outcome"].isin(M.LABEL_OF)].copy()
    labels["label"] = labels["outcome"].map(M.LABEL_OF)
    labels["as_of"] = month_start(labels["inspected_on"])

    train_labels = labels[labels["inspected_on"] < TEST_FROM]
    test_labels = labels[labels["inspected_on"] >= TEST_FROM]
    model = M.fit_supervised(M.training_table(data, train_labels, build_features))

    # Score ALL meters at each test month, then look up where the inspected ones landed.
    rows = []
    for as_of, group in test_labels.groupby("as_of"):
        feats = build_features(data, as_of)
        scores = feats[["meter_id"]].copy()
        scores["reference_score"] = M.reference_scores(feats)
        scores["isolation_score"] = M.isolation_scores(feats)
        scores["supervised_score"] = M.supervised_scores(model, feats)
        for name, weights in WEIGHT_OPTIONS.items():
            s = blend(scores, weights)
            rank = s.rank(ascending=False, method="first")
            part = pd.DataFrame({"meter_id": feats["meter_id"], "score": s, "rank": rank})
            part = group[["meter_id", "label"]].merge(part, on="meter_id")
            rows.append(part.assign(method=name))
    tested = pd.concat(rows, ignore_index=True)

    k = config.INSPECTION_CAPACITY
    base_rate = test_labels["label"].mean()
    results = []
    for name, g in tested.groupby("method", sort=False):
        top = g[g["rank"] <= k]
        positives = g[g["label"] == 1]
        precision = top["label"].mean() if len(top) else float("nan")
        results.append({
            "method": name,
            f"recall@{k}": (positives["rank"] <= k).mean(),
            f"precision@{k}": precision,
            f"lift@{k}": precision / base_rate if len(top) else float("nan"),
            "pr_auc": average_precision_score(g["label"], g["score"]),
            "median_rank_of_confirmed": positives["rank"].median(),
        })
    table = pd.DataFrame(results).round(3)
    table.attrs["summary"] = (f"train: {len(train_labels)} inspections ({int(train_labels['label'].sum())} confirmed) · "
                              f"test: {len(test_labels)} inspections ({int(test_labels['label'].sum())} confirmed) · "
                              f"base rate {base_rate:.2f} · random ranking would put {k / 600:.0%} of confirmed in top {k}")
    return table


def log_evaluation_to_mlflow(result: pd.DataFrame, experiment: str = "gridsense-anomaly") -> None:
    """Log each evaluated model/blend comparison to MLflow when MLFLOW_TRACKING_URI is set."""
    import os

    uri = os.getenv("MLFLOW_TRACKING_URI", "").strip()
    if not uri:
        return
    try:
        import mlflow
    except ImportError:
        return

    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(experiment)
    k = config.INSPECTION_CAPACITY
    for _, row in result.iterrows():
        method = str(row["method"])
        with mlflow.start_run(run_name=method):
            mlflow.log_params({
                "method": method,
                "test_from": TEST_FROM,
                "inspection_capacity_k": k,
                "weights": str(WEIGHT_OPTIONS.get(method, {})),
            })
            metrics = {}
            for col in (f"recall@{k}", f"precision@{k}", f"lift@{k}", "pr_auc", "median_rank_of_confirmed"):
                val = row.get(col)
                if pd.notna(val):
                    metrics[col.replace("@", "_at_")] = float(val)
            if metrics:
                mlflow.log_metrics(metrics)


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    result = evaluate()
    log_evaluation_to_mlflow(result)
    print(result.attrs["summary"])
    print(result.to_string(index=False))