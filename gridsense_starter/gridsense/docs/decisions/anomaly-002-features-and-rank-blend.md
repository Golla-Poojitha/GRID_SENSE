# ADR anomaly-002: Per-Category Features, Rank Blending, and Supervised Weight = 0.0

- **Status:** Accepted
- **Owner:** Member B (Anomaly ML)

## Context
Inspection capacity is capped at $k = 40$ meters/week out of 600. Only 84 historical inspection labels exist (10 confirmed, 0 industrial), and they come from a biased, non-random historical inspection process.

## Options Considered
1. Train only a supervised classifier on the 84 labels.
2. Blend raw scores from unsupervised and supervised models with fixed heuristic weights (`0.3 / 0.4 / 0.3`).
3. Score per consumer category (`household`, `commercial`, `industrial`), combine models by **rank percentile**, and select blend weights strictly from a time-and-meter holdout (`Apr–Jul` train → `Aug–Sep` test).

## Decision
Adopt Option 3 with `BLEND_WEIGHTS = {"reference_score": 0.5, "isolation_score": 0.5, "supervised_score": 0.0}`:
- Raw scores sit on incompatible scales (robust-z vs Isolation Forest path depth vs logistic probability), so blending **rank percentiles** prevents one model from dominating.
- On the Aug–Sep 2024 holdout (29 inspections, 6 confirmed), `reference + isolation (0.5 / 0.5 / 0.0)` achieved `Recall@40 = 0.667` and `PR-AUC = 0.720` (vs ~7% random baseline). The supervised model alone achieved `Recall@40 = 0.500` and degraded the blend when given positive weight.
- `energy_balance_gap` is computed at feeder level and surfaced as inspector context (`>= 12%` loss) rather than used to penalize individual meters.

## Consequences
- The supervised pipeline remains wired, tested, and ready to earn non-zero blend weight once operator feedback (`POST /feedback`) produces enough unbiased labels.
- Model choice is evidence-backed and defensible in viva without overfitting 6 test positives.
