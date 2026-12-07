# services/anomaly: Anomaly Intelligence squad

**Concept:** Machine learning  
**Brief section:** 8.2

## Mission
Rank meters by how much they deserve a human inspection, explain why, and learn from inspection outcomes. Inspection capacity is limited, so the ranking matters more than a yes/no label.

## Data you use
Cleaned `meter_readings`, `meters`, `clean_load`, `weather`, `inspection_labels` (loaded by Platform). Until then, explore `data/raw/`.

## Endpoints you must expose
(Starter specification: `contracts/api/anomaly.yaml`. Every service also exposes `/health`, `/ready` and `/model-info`.)
- `GET /api/v1/anomalies?feeder_id&top_k&since`
- `GET /api/v1/anomalies/{meter_id}`
- `POST /api/v1/anomalies/{meter_id}/feedback`

## What you build
- Feature pipeline with documented definitions
- At least one detector that needs no labels and one model that learns from inspection outcomes, compared against a simple reference rule
- Blending, ranking and a cut-off tied to inspection capacity
- Reasons shown with every flagged meter
- Scoring job and retraining rule
- Evaluation report, model card
- Anomaly Inbox panel in `console/src/features/anomalies/`

## Your choices (justify each in a decision record)
Every modelling method, feature, blend and threshold. Nothing is prescribed.

## What you must not do
- Use accuracy as the headline metric
- Split randomly (split by time and by meter)
- Treat 'unusual' as proof of theft

## Standards that apply
Section 6 (FastAPI) and Section 7 (React) of the brief. Definition of done: Section 9.3. Evaluation criteria: Section 11.

## Running the API

Install dependencies and start from this directory:

```powershell
python -m pip install -r requirements.txt
$env:JWT_SECRET = "a-local-secret-of-your-choice"
python -m app.services.scoring
python -m uvicorn app.main:app --reload --port 8001
```

The API reads `CLEAN_DIR` and `MODEL_DIR` from the shared service config. In local Compose,
`ANOMALY_MODEL_VERSION` selects a versioned artifact under `services/anomaly/models/`
(default: `candidate-${IMAGE_TAG:-local}`), without changing `champion.txt`. The selected
artifact and `anomaly_scores.parquet` must both be available for readiness. A candidate
served this way remains marked `candidate_only`; this does not promote it. `JWT_SECRET`
must be set; protected routes accept HS256 bearer tokens with a role claim of `operator`.

Generate a short lived local operator token with:

```powershell
python scripts/make_dev_token.py
```

Protected endpoints are `GET /api/v1/anomalies`, `GET /api/v1/anomalies/{meter_id}`, and `POST /api/v1/anomalies/{meter_id}/feedback`. Public service endpoints are `/health`, `/ready`, and `/model-info`. Feedback accepts an optional `Idempotency-Key`; retries with the same key return `already_recorded` and HTTP 201. Without a key, retries by the same inspector for the same meter and outcome on the same Kolkata date use the same ID.

Run the API tests from this directory:

```powershell
python -m pytest -q
```

## Suggested layout
```
services/anomaly/
  app/ (main.py, api/v1/, schemas/, services/, repositories/, core/)
  tests/
  Dockerfile
  pyproject.toml
  README.md   (replace this file with your own once you start)
```
