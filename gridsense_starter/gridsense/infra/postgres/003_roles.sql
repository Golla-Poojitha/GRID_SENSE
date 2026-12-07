-- Versioned local role and privilege migration. Run as the PostgreSQL bootstrap user.
-- Passwords are read from the migration container environment and never stored in SQL.
\set ON_ERROR_STOP on
\getenv app_db_password APP_DB_PASSWORD
\getenv pipeline_db_password PIPELINE_DB_PASSWORD
\getenv mlflow_db_password MLFLOW_DB_PASSWORD

SELECT format('CREATE ROLE gridsense_app LOGIN PASSWORD %L', :'app_db_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gridsense_app')
\gexec
SELECT format('ALTER ROLE gridsense_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'app_db_password')
\gexec

SELECT format('CREATE ROLE gridsense_pipeline LOGIN PASSWORD %L', :'pipeline_db_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gridsense_pipeline')
\gexec
SELECT format('ALTER ROLE gridsense_pipeline WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'pipeline_db_password')
\gexec

SELECT format('CREATE ROLE mlflow LOGIN PASSWORD %L', :'mlflow_db_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mlflow')
\gexec
SELECT format('ALTER ROLE mlflow WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'mlflow_db_password')
\gexec
SELECT format('CREATE DATABASE mlflow OWNER mlflow')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'mlflow')
\gexec
GRANT CONNECT ON DATABASE gridsense TO gridsense_app, gridsense_pipeline;
GRANT CONNECT ON DATABASE gridsense TO gridsense_pipeline;
REVOKE CREATE, TEMPORARY ON DATABASE gridsense FROM gridsense_pipeline;
GRANT CONNECT ON DATABASE mlflow TO mlflow;

GRANT USAGE ON SCHEMA public TO gridsense_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO gridsense_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO gridsense_app;
REVOKE ALL PRIVILEGES ON SCHEMA public FROM gridsense_pipeline;
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM gridsense_pipeline;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM gridsense_pipeline;

CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;
GRANT USAGE ON SCHEMA bronze, silver, gold TO gridsense_app;
GRANT SELECT ON ALL TABLES IN SCHEMA bronze, silver, gold TO gridsense_app;
GRANT ALL PRIVILEGES ON SCHEMA bronze, silver, gold TO gridsense_pipeline;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA bronze, silver, gold TO gridsense_pipeline;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA bronze, silver, gold TO gridsense_pipeline;

ALTER DEFAULT PRIVILEGES FOR ROLE gridsense IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO gridsense_app;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO gridsense_app;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense IN SCHEMA public
  REVOKE ALL PRIVILEGES ON TABLES FROM gridsense_pipeline;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense IN SCHEMA public
  REVOKE ALL PRIVILEGES ON SEQUENCES FROM gridsense_pipeline;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense IN SCHEMA bronze
  GRANT ALL PRIVILEGES ON TABLES TO gridsense_pipeline;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense IN SCHEMA silver
  GRANT ALL PRIVILEGES ON TABLES TO gridsense_pipeline;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense IN SCHEMA gold
  GRANT ALL PRIVILEGES ON TABLES TO gridsense_pipeline;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense_pipeline IN SCHEMA bronze
  GRANT SELECT ON TABLES TO gridsense_app;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense_pipeline IN SCHEMA silver
  GRANT SELECT ON TABLES TO gridsense_app;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense_pipeline IN SCHEMA gold
  GRANT SELECT ON TABLES TO gridsense_app;
