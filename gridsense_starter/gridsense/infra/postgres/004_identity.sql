-- Persistent local identities and permission-scoped roles for the Platform API.
CREATE SCHEMA IF NOT EXISTS platform;

CREATE TABLE IF NOT EXISTS platform.roles (
  name TEXT PRIMARY KEY,
  base_role TEXT NOT NULL CHECK (base_role IN ('admin', 'operator', 'planner', 'engineer')),
  permissions TEXT[] NOT NULL DEFAULT '{}',
  is_builtin BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS platform.users (
  username TEXT PRIMARY KEY,
  password_hash TEXT NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
  role_name TEXT NOT NULL REFERENCES platform.roles(name) ON UPDATE CASCADE ON DELETE RESTRICT,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

GRANT USAGE ON SCHEMA platform TO gridsense_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA platform TO gridsense_app;
ALTER DEFAULT PRIVILEGES FOR ROLE gridsense IN SCHEMA platform
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO gridsense_app;
