"""Priority of a complaint - computed by CODE, never by the LLM (handoff + README "must not").

    priority = W_SAFETY * safety_hazard + W_CRITICAL * critical_facility
             + W_CUSTOMERS * ln(1 + affected_customers) + W_AGE * min(outage_hours, AGE_CAP_H)

Weights follow SOP-01 §5.1 order: safety > critical facility > customers affected > outage age.
Each weight is larger than the MAXIMUM of everything below it, so the SOP order always holds:
    20 > 8 + ln(51) + 0.15*12 (= 13.7)      and      8 > ln(51) + 1.8 (= 5.7)
"""
import math
import re
from dataclasses import dataclass

W_SAFETY, W_CRITICAL, W_CUSTOMERS, W_AGE = 20.0, 8.0, 1.0, 0.15
AGE_CAP_H = 12.0

CRITICAL_WORDS = re.compile(
    r"hospital|clinic|nursing home|dialysis|icu|oxygen|water pump|pumping station|water works|"
    r"fire station|police|ambulance|emergency service",
    re.IGNORECASE,
)
FEEDER_WIDE = {"outage_feeder"}


@dataclass
class PriorityInputs:
    safety_hazard: bool
    category: str
    complaint_text: str
    feeder_customers: int | None          # from get_feeder_status (None if unknown)
    feeder_in_outage: bool                # an outage event is active on the feeder
    cluster: bool                         # SOP-01 §4.1 cluster found by get_nearby_complaints
    outage_hours: float                   # age of the outage (0 if none)


def critical_facility(text: str) -> tuple[bool, str | None]:
    """Deterministic: does the complaint mention a hospital, water pumping station or emergency service?"""
    m = CRITICAL_WORDS.search(text or "")
    return (True, m.group(0).lower()) if m else (False, None)


def affected_customers(p: PriorityInputs) -> tuple[int, str]:
    """Whole feeder if it is a feeder-level problem, otherwise this one customer."""
    feeder_level = p.feeder_in_outage or p.cluster or p.category in FEEDER_WIDE
    if feeder_level and p.feeder_customers:
        why = "active outage" if p.feeder_in_outage else "complaint cluster" if p.cluster else "feeder outage reported"
        return p.feeder_customers, f"whole feeder ({why})"
    return 1, "single customer"


def compute_priority(p: PriorityInputs) -> tuple[float, dict]:
    """Return (score, breakdown). The breakdown shows every input, weight and contribution."""
    crit, crit_word = critical_facility(p.complaint_text)
    customers, customers_why = affected_customers(p)
    hours = max(0.0, min(float(p.outage_hours or 0.0), AGE_CAP_H))

    parts = {
        "safety_hazard": {"value": int(p.safety_hazard), "weight": W_SAFETY,
                          "contribution": W_SAFETY * int(p.safety_hazard)},
        "critical_facility": {"value": int(crit), "weight": W_CRITICAL, "contribution": W_CRITICAL * int(crit),
                              "evidence": crit_word},
        "affected_customers": {"value": customers, "weight": W_CUSTOMERS,
                               "contribution": round(W_CUSTOMERS * math.log1p(customers), 3), "basis": customers_why},
        "outage_hours": {"value": round(hours, 2), "weight": W_AGE, "contribution": round(W_AGE * hours, 3),
                         "cap_h": AGE_CAP_H},
    }
    score = round(sum(part["contribution"] for part in parts.values()), 3)
    breakdown = {"formula": "20*safety + 8*critical + 1*ln(1+customers) + 0.15*min(hours,12)",
                 "order": "SOP-01 §5.1: safety > critical facility > customers affected > outage age",
                 "components": parts, "score": score}
    return score, breakdown
