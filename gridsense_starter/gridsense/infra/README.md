# Platform infrastructure

## Local services

`compose.yaml` provides PostgreSQL, Azurite for local Blob Storage development, and three separately built medallion images:

1. **Bronze** hashes raw files, writes them to the configured Azure Blob container, reads CSV/CSV.GZ rows back from Blob, and stores the raw cells plus content-addressed locations in `bronze.raw_rows` and `bronze.files`.
2. **Silver** consumes the Bronze Postgres rows, downloads the registered source objects to run the existing clean-data pipeline, writes canonical records to `silver.records`, and trains a versioned candidate model. Candidate weights are stored in the shared model volume; Silver never changes the champion pointer.
3. **Gold** publishes model outputs to `gold.model_outputs` with run and model-version provenance.

The SQL schemas are initialized from `contracts/tables.sql` and `postgres/002_medallion.sql` when the PostgreSQL volume is first created. The shared contract tables remain in `public`; the three layer schemas hold medallion data and metadata. Raw source bytes remain immutable in Blob; Bronze Postgres stores CSV row values as JSONB and keeps pointers for non-CSV files.

### Start the medallion pipeline

From `gridsense_starter/gridsense/infra`, copy `../.env.example` to `../.env` and set `DB_PASSWORD`, `JWT_SECRET`, and `AZURE_STORAGE_CONNECTION_STRING`. Keep the local database password URL-safe or percent-encode it in `DATABASE_URL`. For local Azurite, use this development-only connection string:

```text
DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://azurite:10000/devstoreaccount1;
```

Then start the local database, Blob emulator, and the three pipeline images:

```powershell
docker compose --env-file ../.env -f compose.yaml up --build
```

The medallion containers run in order and exit after their batch completes. Re-running the command is safe: Blob names and Bronze records are content-addressed, Silver records have deterministic keys, and Gold outputs have `(run_id, item_id)` keys. Do not run the compose project with production credentials against an untrusted dataset.

Use `docker compose --env-file ../.env -f compose.yaml down` to stop services. `down -v` also deletes the local Postgres, Blob, clean-data and model volumes.

### Application images

The `apps` Compose profile includes the Anomaly API and console images plus image references for Platform, Forecast, Knowledge, and Agent APIs. The last four images are owned by their respective squads and must be built/tagged before starting the profile:

```powershell
docker compose --env-file ../.env -f compose.yaml --profile apps up --build
```

Silver produces a **candidate** model and score file. The anomaly API requires a reviewed champion model before it can become ready. Promote a candidate only after the model owner's validation/test gate and approval; keep a previous version for rollback. Do not use classification accuracy to gate anomaly ranking; use the anomaly squad's documented ranking metrics.

The production Azure storage connection string belongs in an uncommitted `.env` locally or a secret store in deployment. Do not commit credentials or use the Azurite development key in cloud environments. Container image tags must identify a commit or release; never use `latest`.
