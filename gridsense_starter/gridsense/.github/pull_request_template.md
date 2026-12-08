## Summary

<!-- Briefly describe what this PR changes and why. -->

## Affected Areas

- [ ] `contracts/` (requires review from Platform and all affected consuming squads)
- [ ] `services/platform/` / `infra/`
- [ ] `services/anomaly/`
- [ ] `services/forecast/`
- [ ] `services/knowledge/`
- [ ] `services/agent/`
- [ ] `console/`
- [ ] `docs/`

## Verification Checklist (Pass Gates)

- [ ] Unit, API, and contract tests pass locally for every touched service
- [ ] No secrets, `.env` files, or raw data modifications in this diff
- [ ] Private routes enforce Bearer JWT + RBAC (`401`/`403`) and uniform `{code, message, request_id}` errors
- [ ] Any contract change is additive-only and reflected in `contracts/api/*.yaml` and/or `contracts/tables.sql`
- [ ] Relevant ADR / model card / runbook updated (if behavior or architecture changed)
