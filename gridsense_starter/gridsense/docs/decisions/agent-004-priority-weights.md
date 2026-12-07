# Decision record

**Title:** Priority function and weights
**Squad / author:** Operations Agent squad
**Status:** accepted

## Context
SOP-01 §5.1: safety hazard first, then critical facilities, then number of customers affected, then age of the outage.
The README forbids deciding priority inside the prompt.

## Options considered
1. Ask the LLM for a priority.
2. Strict lexicographic sort.
3. Weighted score `w1*ln(1+customers) + w2*critical + w3*safety + w4*hours` with weights chosen so the SOP order holds.

## Decision
Option 3 with safety 20, critical facility 8, customers 1 (ln), age 0.15 per hour capped at 12 h. Each weight exceeds the
maximum of everything below it (20 > 8 + ln 51 + 1.8; 8 > ln 51 + 1.8), so the SOP order can never be broken, while a
single number still ranks a queue and shows a breakdown. `ln` gives diminishing returns for customer counts.
Critical facilities are detected by keywords after removing place names ("Hospital Road" is not a hospital - found by
testing). Customers = whole feeder when an outage is active, a cluster exists or the category is outage_feeder.
Unit tests assert the SOP order with extreme inputs.

## Consequences
Consistent, testable, auditable (breakdown stored and shown), adjustable in one file. Weights are policy, not learned;
revisit with operations staff if the SOP changes.
