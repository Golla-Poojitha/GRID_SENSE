CREATE TABLE IF NOT EXISTS platform.dataset_jobs (
  run_id TEXT PRIMARY KEY,
  file_sha256 TEXT NOT NULL UNIQUE REFERENCES bronze.files(sha256),
  filename TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('queued','running','succeeded','failed')),
  rows_in BIGINT NOT NULL DEFAULT 0,
  drift DOUBLE PRECISION,
  drift_features JSONB NOT NULL DEFAULT '[]'::jsonb,
  candidate_version TEXT,
  champion_before TEXT,
  champion_after TEXT,
  error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS dataset_jobs_status_created_idx
  ON platform.dataset_jobs(status, created_at);

GRANT USAGE ON SCHEMA bronze, platform TO gridsense_app, gridsense_pipeline;
GRANT SELECT, INSERT ON bronze.files TO gridsense_app;
GRANT SELECT, INSERT ON bronze.raw_rows TO gridsense_app;
GRANT SELECT, INSERT ON platform.dataset_jobs TO gridsense_app;
GRANT SELECT, UPDATE ON bronze.files, bronze.raw_rows TO gridsense_pipeline;
GRANT SELECT, INSERT, UPDATE ON platform.dataset_jobs TO gridsense_pipeline;
