# Generated data-quality reports

The local `pipeline` Compose job writes timestamped data-quality summaries here after Bronze, Silver and Gold complete. Reports contain aggregate counts and idempotency checks only; raw cell values stay in the read-only `data/raw/` input. Local report output is ignored by Git.
