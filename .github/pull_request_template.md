## Summary
- What changed and why:

## Squad / Scope
- [ ] Platform / MLOps (`services/platform`, `infra`, `console/src/app`)
- [ ] Anomaly ML (`services/anomaly`, `console/src/features/anomalies`)
- [ ] Forecast DL (`services/forecast`, `console/src/features/forecast`)
- [ ] Knowledge RAG (`services/knowledge`, `console/src/features/knowledge`)
- [ ] Operations Agent (`services/agent`, `console/src/features/operations`)
- [ ] Shared Contract (`contracts/` — requires approval from all affected squads)

## Pass-Gate & Quality Checklist
- [ ] No secrets or `.env` files committed
- [ ] Authentication and RBAC preserved on all non-public routes
- [ ] Unit, API, and contract tests added/updated and passing
- [ ] Degraded-mode and error envelope (`{code, message, request_id}`) behavior preserved
- [ ] Relevant docs updated (ADR, model/index card, runbook, or data quality report)
