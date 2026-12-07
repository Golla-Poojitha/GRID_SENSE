CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

-- Bronze keeps immutable Blob pointers and upload provenance in PostgreSQL.
CREATE TABLE IF NOT EXISTS bronze.files (
  sha256 TEXT PRIMARY KEY,
  source_path TEXT NOT NULL,
  blob_name TEXT NOT NULL,
  size_bytes BIGINT NOT NULL,
  raw_rows BIGINT NOT NULL DEFAULT 0,
  uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS bronze.raw_rows (
  file_sha256 TEXT NOT NULL REFERENCES bronze.files(sha256),
  row_number BIGINT NOT NULL,
  payload JSONB NOT NULL,
  PRIMARY KEY (file_sha256, row_number)
);

-- Silver holds retry-safe canonical records emitted by the clean-data job.
CREATE TABLE IF NOT EXISTS silver.records (
  table_name TEXT NOT NULL,
  row_hash TEXT NOT NULL,
  payload JSONB NOT NULL,
  loaded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (table_name, row_hash)
);
CREATE INDEX IF NOT EXISTS silver_records_table_name_idx ON silver.records (table_name);

CREATE TABLE IF NOT EXISTS silver.model_candidates (
  model_version TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  data_as_of TIMESTAMPTZ NOT NULL,
  training_rows INTEGER NOT NULL,
  training_confirmed INTEGER NOT NULL,
  model_info JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Gold stores scored outputs with their model and run provenance.
CREATE TABLE IF NOT EXISTS gold.model_outputs (
  run_id TEXT NOT NULL,
  item_id TEXT NOT NULL,
  model_version TEXT NOT NULL,
  output JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (run_id, item_id)
);
