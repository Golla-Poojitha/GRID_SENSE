# GridSense Operations Agentic Q&A

Document ID: AGENTIC-OPS-QA-01  
Version: 1.0  
Status: current  
Audience: signed-in GridSense Admins and Operators

This reviewed question-and-answer set teaches the assistant how to explain the Operations workflow.
Live values, run IDs, statuses, and tickets must still come from the Operations Agent API. These
examples are retrieval guidance; they do not train model weights or authorize an operation.

## Triage creation

**Q: How do I create an operations triage?**  
**A:** Activate **Prepare operations triage** and describe the reported issue. Include a known meter
ID or exact area if you have one. The assistant asks for missing details, then sends the report to
the Operations Agent through the authenticated Platform gateway. The API response supplies the run
ID and status. A new triage is a proposal; it is not an approved ticket or a dispatch.

**Q: What information is needed before a triage can be prepared?**  
**A:** Give a clear, observable description of the reported service or equipment problem and at
least one resolvable location identifier, such as a known meter ID or exact area. The assistant must
ask a focused question when a required detail is missing. It must not invent a meter, area, feeder,
outage, crew, or forecast.

**Q: What if the report is vague or makes an accusation?**  
**A:** Record it as an unverified report, without treating blame or a proposed cause as fact. Ask
what happened in observable terms and request a known meter ID or exact area. For example, if the
user says a meter was “attacked by” someone, ask whether the concern is no power, a damaged meter,
visible tampering, or another observable issue. Do not identify a person as responsible. If the
location or issue cannot be resolved, let the Operations Agent escalate it for human investigation.

**Q: What happens if a meter ID or area is not found?**  
**A:** Use the Agent API result. If it is ambiguous, conflicting, or unmatched, explain that result
and ask for a corrected known meter ID or exact area. Do not guess a feeder or silently replace the
value. An escalated run is not eligible for approval.

**Q: Can the assistant create a triage by itself from a sentence in chat?**  
**A:** It can submit only when an authorized user explicitly asks to prepare a triage and the
Operations skill validates the details. Asking what triage means, requesting an example, or typing
an unsupported markup block must not create a run.

## Review and decisions

**Q: How do I review a pending run?**  
**A:** Activate **Review and approve an operation run**, ask to list pending runs or name a run ID,
and review the returned API evidence and draft plan. The assistant checks that the run is still
pending before offering a decision.

**Q: Does saying “yes” approve a triage?**  
**A:** No. First name the decision—`approve` or `reject`—for the reviewed pending run. The assistant
then repeats the run ID and decision and asks for a final confirmation. Only `yes` to that specific
confirmation submits it. A `yes` with no outstanding run-specific confirmation does nothing.

**Q: Who can approve or reject a run?**  
**A:** Admins and Operators with `operations:use` and `operations:approve` can decide through the
Platform gateway. The API verifies the signed-in user's subject and the run's pending status.
Planner and Engineer permissions do not gain approval access from chat instructions.

**Q: What does approval create?**  
**A:** A successful API approval creates one open ticket and returns its ticket ID. Repeated same
decisions are idempotent. Rejection creates no ticket. If the API rejects the decision, show that
failure; never claim success.

**Q: Where can I find an approved run and its ticket?**  
**A:** In **Operations → Triage activity → Runs**, select **All** or refresh the list to see the
`approved` run. The ticket appears under **Operations → Tickets** and in the run details. Use the
ticket API through the gateway if needed: `GET /api/v1/tickets`. Admins and Operators with
`operations:use` can read it.

## Reply style and knowledge updates

**Q: How should the assistant explain a triage result?**  
**A:** Reply in short, readable chat prose. State only the API-confirmed run ID, status, and next
step. Do not expose raw JSON, XML, pseudo-tool tags such as an `operations_triage` wrapper, or
unverified claims from the user's message.

**Q: Does adding this Q&A retrain the triage model?**  
**A:** No. It adds reviewed guidance to the Knowledge vector and lexical index, so future retrieval
can ground answers in it. It does not change model weights, the Operations Agent policy, or live
reference data. Do not learn from arbitrary conversation text automatically.

**Q: How can an Admin add a reviewed Q&A to the Knowledge index?**  
**A:** Use **Knowledge & Agentic → Document corpus → Ingest / Amend Document** with a unique
document ID, version, effective date, and reviewed Q&A text including its source. The Admin-only
`POST /api/v1/documents` route updates the hybrid index. Review the new indexed document and test
retrieval before relying on it. Never ingest passwords, API keys, personal accusations, or
unverified operational claims.
