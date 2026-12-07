# Decision: PostgreSQL medallion layers with Azure Blob Bronze landing

**Squad / author:** Platform and MLOps  
**Status:** accepted for the local Compose starter

## Context

GridSense needs an idempotent raw-data landing path, a cleaned training layer, and versioned model output storage. The team corrected the original Cosmos DB proposal to PostgreSQL. Existing shared tables are defined in `contracts/tables.sql`; anomaly cleaning and model functions are owned by the Anomaly squad.

## Options considered

1. Put raw file bytes and all clean data directly in PostgreSQL.
2. Keep raw files in Azure Blob, store Bronze row records and file provenance in PostgreSQL, materialize canonical Silver rows in PostgreSQL, and persist Gold model outputs in PostgreSQL.
3. Use separate databases per medallion stage.

## Decision

Use Azure Blob Storage for immutable raw-file objects. The Bronze container hashes, uploads, and reads CSV/CSV.GZ objects back from Blob before inserting their raw header/value rows into `bronze.raw_rows` and the file manifest into `bronze.files`. Silver consumes those Bronze rows, downloads the registered source objects to invoke the existing cleaning pipeline, stores canonical records in `silver.records`, trains a versioned model candidate with the existing anomaly services, and persists candidate metadata. Gold stores the model's scored outputs with run and model-version keys.

Build one non-root Docker image for each stage. Compose uses PostgreSQL and Azurite locally; the same Blob client accepts an Azure Storage connection string for a real account. The existing Anomaly model code remains owned by its squad. Silver writes candidate artifacts and does not update the champion pointer.

## Consequences

Bronze row JSON is generic, preserving source headers and cell strings so validation remains possible; Silver is the canonical row representation. Postgres contains duplicate raw row content alongside Blob objects, increasing storage use but making the Bronze layer queryable and auditable. The local batch pipeline is not a production scheduler and needs resource sizing, retention, managed identity, and operational alerts before cloud deployment.

The Forecast, Knowledge, Agent, and Platform API image references are included in the optional Compose `apps` profile, but those images remain owned and built by their squads. The anomaly API also needs an approved champion model before it is ready.
