# Operations Agent - architecture note

```mermaid
flowchart LR
    UI[Operations panel<br/>console/src/features/operations] -->|JWT operator| API[FastAPI /api/v1]
    API --> AG[TriageAgent<br/>bounded loop]
    AG --> EX[Extraction<br/>LLM + Pydantic]
    AG --> FR[Feeder resolution<br/>pure code]
    AG --> TL[call_tool<br/>allow-list + validation + timeout]
    TL --> LOCAL[(feeders, meters,<br/>complaints, outages, crews)]
    TL -->|operator JWT| FC[Forecast API]
    TL -->|operator JWT| AN[Anomaly API]
    TL -->|operator JWT| KN[Knowledge API]
    AG --> PR[Priority<br/>pure code]
    AG --> PL[Plan draft<br/>LLM + code checks]
    AG --> ST[(SQLite store<br/>agent_runs, agent_steps,<br/>tickets, audit_log)]
    API -->|POST /approve only| ST
```

**Who decides what**

| Decision | Decided by | Why |
|---|---|---|
| What the complaint says (category, hazard, place, language) | LLM, validated by Pydantic; safety keywords can only switch hazard ON | Free text needs language understanding |
| Which feeder | Code | Must be exact and explainable; never guessed |
| Which tool next | Code, from observations (category, feeder status, outage) | Complaint text must not change tools; behaviour testable |
| Priority | Code | Consistent, testable, auditable, adjustable weights |
| Ticket text, crew suggestion, customer message | LLM, from verified facts only; crew checked against the available list; template fallback | Drafting text is what the model is good at |
| Whether anything happens | Named human via `/approve` | Safety and accountability |

**Run states**: `running` -> `pending_approval` -> `approved` / `rejected`, or `running` -> `escalated`
(extraction failed, feeder not resolved, unclear complaint, critical tool failed, step/time budget exhausted).

**Hand-over to a human** (brief 11.4): hazards (flagged, supervisor), low feeder confidence (flag), conflicting evidence,
tool failure, budget exhausted, unclear complaint.

**Audit**: every tool call (`agent_steps`), every start/finish/decision (`audit_log` with actor + request_id),
the plan, feeder evidence and priority breakdown are stored per run and shown in the console.
