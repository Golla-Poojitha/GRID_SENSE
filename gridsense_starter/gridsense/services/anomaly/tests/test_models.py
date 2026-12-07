import numpy as np
import pandas as pd

from app.core import config
from app.services import models
from app.services.scoring import blend, score_meters


class _NeutralProbabilityModel:
    def predict_proba(self, values):
        return np.tile([0.5, 0.5], (len(values), 1))


def _features():
    rng = np.random.default_rng(2024)
    count = 40
    frame = pd.DataFrame({
        "meter_id": [f"M{i:06d}" for i in range(1, count + 2)],
        "feeder_id": "F01",
        "category": "home",
        "load_factor": rng.normal(0.5, 0.025, count + 1),
        "night_day_ratio": rng.normal(0.55, 0.04, count + 1),
        "zero_streak_max": rng.integers(0, 3, count + 1),
        "week_change": rng.normal(0, 0.03, count + 1),
        "peer_z": rng.normal(0, 0.08, count + 1),
        "feeder_corr": rng.normal(0.7, 0.04, count + 1),
        "temp_sensitivity": rng.normal(0, 0.02, count + 1),
        "energy_balance_gap": 0.1,
        "coverage": rng.normal(0.98, 0.01, count + 1),
    })
    flat = frame.index[-1]
    frame.loc[flat, ["load_factor", "night_day_ratio", "feeder_corr"]] = [0.99, 1.0, -0.05]
    return frame


def test_reference_and_isolation_scores_put_flatline_at_top_and_are_repeatable():
    features = _features()
    flat_idx = features.index[-1]
    reference = models.reference_scores(features)
    first = models.isolation_scores(features)
    second = models.isolation_scores(features)
    assert reference.idxmax() == flat_idx
    assert first.idxmax() == flat_idx
    pd.testing.assert_series_equal(first, second)


def test_fill_missing_uses_category_median():
    features = _features()
    features.loc[0, "load_factor"] = np.nan
    filled = models.fill_missing(features)
    expected = features.groupby("category")["load_factor"].transform("median").iloc[0]
    assert filled.loc[0, "load_factor"] == expected
    assert expected != 0


def test_supervised_scores_and_blend_are_probabilities():
    features = _features()
    training = features.iloc[:20].copy()
    training[models.SCORING_FEATURES] = models.fill_missing(training)
    training["label"] = [0] * 10 + [1] * 10
    fitted = models.fit_supervised(training)
    predictions = models.supervised_scores(fitted, features)
    assert predictions.between(0, 1).all()

    scores = pd.DataFrame({"reference_score": predictions, "isolation_score": predictions[::-1].to_numpy(),
                           "supervised_score": predictions})
    blended = blend(scores)
    assert blended.between(0, 1).all()


def test_score_meters_ranks_flags_and_explains_flatline(monkeypatch):
    features = _features()
    monkeypatch.setattr(config, "INSPECTION_CAPACITY", 5)

    scored = score_meters(features, _NeutralProbabilityModel())
    assert scored["rank"].tolist() == list(range(1, len(features) + 1))
    assert int(scored["flagged"].sum()) == 5
    assert scored.iloc[0]["meter_id"] == features.iloc[-1]["meter_id"]
    assert scored["reasons"].map(bool).all()
    assert any("Flat usage" in reason for reason in scored.iloc[0]["reasons"])
