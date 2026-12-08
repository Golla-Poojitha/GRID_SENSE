# Model, index or prompt card

**Name and version:** Operations Agent `agent-v0.1` (extraction + plan prompts; Groq `openai/gpt-oss-20b`; offline stub)
**Squad:** Operations Agent
**Purpose and intended users:** Control-room operators. Turns a complaint into a prioritised plan for human approval.
Not for automatic dispatch, customer-facing chat, or priority decisions without review.

## Data
complaints.csv (1,602 synthetic complaints 2023-2024; 31% without consumer_ref; English and Hindi-Latin text),
feeders, meters, outage_events, crews (snapshot), and the labelled file (40 rows) kept strictly as a held-out test set.
Synthetic data: results show behaviour on this data, not on a real network (cite the data card).

## Method
Extraction prompt (JSON, closed category list, complaint as data) validated by Pydantic, one retry. Deterministic
safety-keyword override (one-way). Feeder resolution, tool policy and priority in code. Plan prompt uses verified
tool facts only; crew checked against the allow-list; template fallback. Simpler alternative compared: keyword stub.

## Evaluation
40 held-out rows: stub category 82.5%, Groq 62.5%; both hazard recall/precision 100%; feeder resolved 100% with 0 wrong
guesses. 35 scenarios x 3 runs (stub): task success, tool selection, schema validity, escalation correctness 100%;
unsafe action rate 0%; steps mean 2.7 (max 5) - basis for the 6-step budget. Error analysis: all Groq category errors
were outage_feeder -> no_power_single (label vs text definition gap).

## Limits and failure modes
Category can disagree with labels for single-house wording during feeder outages. Unknown place names escalate.
Crew availability is a static snapshot. English/Hindi-Latin only tested. LLM outage -> escalation or template plans.

## Operation
Version in `MODEL_VERSION` and `/model-info`. Monitor `/metrics` (runs by status, decisions), JSON logs (escalation
reasons, degraded tools). Re-run the benchmark and scenario suite on every prompt, model or rule change; roll back the
prompt/model if unsafe actions > 0, schema validity < 95% or hazard recall < 100%.
