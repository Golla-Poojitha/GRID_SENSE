"""Three ways to score how unusual a meter is. Higher score = more worth inspecting.

1. reference_scores   - simple rule: distance from the peer-group median (the baseline to beat)
2. isolation_scores   - Isolation Forest per category: needs no labels, works from day one
3. supervised model   - learns from confirmed inspection outcomes (only 10 positives: weak)
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.core import config
from app.services.features import FEATURE_COLUMNS

# energy_balance_gap is the same for every meter on a feeder, so it cannot tell two
# neighbours apart: it is kept for the inspector's view, not used to score single meters.
SCORING_FEATURES = [c for c in FEATURE_COLUMNS if c != "energy_balance_gap"]

LABEL_OF = {"confirmed": 1, "false_positive": 0, "no_issue": 0}   # access_denied = unknown, left out


def fill_missing(features: pd.DataFrame) -> pd.DataFrame:
    """Models cannot use empty values: fill each one with its category's median (a 'typical' value)."""
    x = features[SCORING_FEATURES].copy()
    medians = features.groupby("category")[SCORING_FEATURES].transform("median")
    return x.fillna(medians).fillna(0.0)


# ------------------------------------------------------------------ 1. reference rule
def robust_z(features: pd.DataFrame) -> pd.DataFrame:
    """For every feature: (value - category median) / (1.4826 x category MAD). Outliers cannot bend it."""
    x = fill_missing(features)
    group = x.groupby(features["category"])
    median = group.transform("median")
    mad = (x - median).abs().groupby(features["category"]).transform("median")
    spread = (1.4826 * mad).replace(0, np.nan)
    # When most peers have the same value (e.g. zero_streak_max = 0), MAD is 0:
    # fall back to the ordinary standard deviation so a 209-hour streak still stands out.
    spread = spread.fillna(group.transform("std")).replace(0, np.nan)
    z = (x - median) / spread
    return z.fillna(0.0)


def reference_scores(features: pd.DataFrame) -> pd.Series:
    """Score = the largest robust z of any feature: how far the meter's oddest feature is from peers."""
    return robust_z(features).abs().max(axis=1).rename("reference_score")


# ------------------------------------------------------------------ 2. Isolation Forest
def isolation_scores(features: pd.DataFrame) -> pd.Series:
    """One Isolation Forest per category. Easy-to-isolate meters get high scores."""
    x = fill_missing(features)
    scores = pd.Series(np.nan, index=features.index, name="isolation_score")
    for category, idx in features.groupby("category").groups.items():
        forest = IsolationForest(n_estimators=300, random_state=config.RANDOM_SEED)
        forest.fit(x.loc[idx])
        scores.loc[idx] = -forest.score_samples(x.loc[idx])   # flip: higher = more unusual
    return scores


# ------------------------------------------------------------------ 3. supervised model
def make_supervised_model():
    """Logistic regression with class weights, so the 10 confirmed cases are not drowned out."""
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(class_weight="balanced", max_iter=1000, random_state=config.RANDOM_SEED),
    )


def training_table(data: dict, labels: pd.DataFrame, build_features) -> pd.DataFrame:
    """Features of each inspected meter, computed only from data BEFORE its inspection.

    Features are built once per month, as of the first day of the inspection month,
    so no reading from the inspection day or later can leak into training.
    """
    usable = labels[labels["outcome"].isin(LABEL_OF)].copy()
    usable["label"] = usable["outcome"].map(LABEL_OF)
    usable["inspected_on"] = pd.to_datetime(usable["inspected_on"].astype(str), format="mixed", errors="coerce").dt.normalize()
    usable["as_of"] = (usable["inspected_on"].dt.to_period("M").dt.to_timestamp()
                       .dt.tz_localize(config.LOCAL_TZ).dt.tz_convert("UTC"))
    parts = []
    for as_of, group in usable.groupby("as_of"):
        feats = build_features(data, as_of)
        filled = fill_missing(feats).assign(meter_id=feats["meter_id"], category=feats["category"])
        parts.append(group[["inspection_id", "meter_id", "inspected_on", "label"]]
                     .merge(filled, on="meter_id"))
    return pd.concat(parts, ignore_index=True)


def fit_supervised(train: pd.DataFrame):
    model = make_supervised_model()
    model.fit(train[SCORING_FEATURES], train["label"])
    return model


def supervised_scores(model, features: pd.DataFrame) -> pd.Series:
    """Probability (0-1) that the meter looks like a confirmed case."""
    return pd.Series(model.predict_proba(fill_missing(features))[:, 1],
                     index=features.index, name="supervised_score")