# Decision record

**Title:** Run store and idempotent approval
**Squad / author:** Operations Agent squad
**Status:** accepted (revisit when the Platform Postgres is available to the agent)

## Context
Runs, steps, tickets and audit must persist, follow `contracts/tables.sql`, and approval must create at most one ticket
even on double clicks or concurrent requests.

## Options considered
1. In-memory dictionaries.
2. SQLite file with the tables.sql shapes.
3. Platform Postgres.

## Decision
SQLite now (no server, built into Python, same table shapes), behind one repository file so moving to Postgres replaces
only `run_store.py`. Approval is a single conditional update (`... WHERE status='pending_approval'`) followed by
`INSERT OR IGNORE` into `tickets` with `UNIQUE(run_id)`; repeating the same decision returns the same result, a different
decision returns 409, `approved_by` must equal the JWT `sub`. Every decision is written to `audit_log`.

## Consequences
Double-click safe and race safe (database enforces uniqueness). One writer process only; for several replicas switch
to Postgres.
