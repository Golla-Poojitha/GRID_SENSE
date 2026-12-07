import pytest

from app.services.priority import AGE_CAP_H, PriorityInputs, compute_priority


def score(**overrides):
    base = dict(safety_hazard=False, category="no_power_single", complaint_text="no power", feeder_customers=50,
                feeder_in_outage=False, cluster=False, outage_hours=0.0)
    base.update(overrides)
    return compute_priority(PriorityInputs(**base))


def test_single_customer_baseline():
    s, b = score()
    assert s == pytest.approx(0.693, abs=1e-3)
    assert b["components"]["affected_customers"]["value"] == 1


def test_sop01_order_safety_beats_everything_else():
    assert score(safety_hazard=True)[0] > score(complaint_text="hospital", feeder_in_outage=True, outage_hours=99)[0]


def test_sop01_order_critical_facility_beats_customers_and_age():
    assert score(complaint_text="no power at the hospital")[0] > score(feeder_in_outage=True, outage_hours=99)[0]


def test_sop01_order_customers_before_age():
    assert score(feeder_in_outage=True, outage_hours=0)[0] > score(outage_hours=0)[0]


def test_outage_age_is_capped():
    assert score(feeder_in_outage=True, outage_hours=500)[0] == score(feeder_in_outage=True, outage_hours=AGE_CAP_H)[0]


def test_breakdown_adds_up_and_names_evidence():
    s, b = score(safety_hazard=True, complaint_text="sparking near water pumping station", cluster=True, outage_hours=2)
    total = sum(part["contribution"] for part in b["components"].values())
    assert s == pytest.approx(total, abs=1e-6)
    assert b["components"]["critical_facility"]["evidence"] == "water pump"
    assert b["components"]["affected_customers"]["basis"].startswith("whole feeder")
