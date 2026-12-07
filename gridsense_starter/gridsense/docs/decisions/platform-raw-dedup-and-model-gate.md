# Decision: raw upload deduplication and model gate

**Squad / author:** Platform and MLOps  
**Status:** accepted for raw-file duplicate check; proposed for model retraining gate

## Context

New raw datasets will arrive through GitHub. Re-uploading the same file under a second name must not trigger duplicate ingestion. New data can also change model behavior, but training and promotion are owned by separate model squads and the starter does not provide a shared retraining or registry interface.

## Options considered

1. Compare raw filenames only.
2. Compare SHA-256 content hashes in pull-request CI.
3. Retrain and promote any model whenever a raw file changes.

## Decision

Use SHA-256 over raw file bytes to reject changed raw files that match another file already present in `data/raw/`, including duplicates introduced together in one pull request. Keep the raw input unchanged. This catches exact duplicate uploads regardless of filename while keeping CI independent of data-specific Python packages.

Treat drift as a trigger for candidate evaluation, not direct promotion. Anomaly gates use the owner's time-based ranking evaluation (Recall@k, Precision@k, Lift@k and PR-AUC), not accuracy. A candidate must retain validation and test metrics, data/code provenance, a versioned artifact and a rollback path. Forecast gates must be set with the Forecast squad using its own agreed error metrics.

## Consequences

Byte hashing does not detect semantically equivalent files with different bytes, encodings or row order. A canonical row-level duplicate check may be added to ingestion after format schemas are agreed. CI currently enforces the byte-hash check only. Automatic candidate retraining and promotion remain disabled until the model squads approve executable entry points, drift thresholds, quality gates and an artifact registry/promotion interface. In particular, do not invoke the anomaly scoring CLI as a promotion workflow because its current implementation updates `champion.txt` while scoring.

Revisit this decision when the shared model registry and owner-approved retraining interfaces are available.
