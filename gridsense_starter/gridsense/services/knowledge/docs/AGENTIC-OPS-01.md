# GridSense Agentic Operations Skills Runbook

Document ID: AGENTIC-OPS-01  
Version: 1.0  
Status: current  
Audience: signed-in GridSense Admins and Operators

## 1. Skill access

Admins and Operators with `operations:use` can prepare triage runs. To review decisions, the account must also have `operations:approve`. Planner and Engineer roles do not receive these operational skills by default. Skills shown in the console are based on the permissions in the signed-in JWT; a chat request cannot grant or borrow another role's permissions.

The two stackable Agentic skills are **Prepare operations triage** and **Review and approve an operation run**. Select both to prepare a run and continue to review in one chat. The Agentic assistant still calls the Operations Agent through the authenticated Platform gateway.

## 2. Prepare a grounded triage

Start with a clear instruction and what happened. Include at least one location identifier the Operations Agent can resolve: a known meter ID such as `M000105`, or an exact known area name. An existing complaint may also be triaged from the Operations complaint inbox, which supplies its recorded meter and area values.

Example requests:

- `Prepare a triage: no power reported at Harbour Road, meter M000105.`
- `Prepare a triage for a damaged overhead wire. The area is Granite Yard.`
- `What details do you need to prepare a triage?`

If the issue or location is missing or unclear, the assistant asks a focused follow-up question and waits for the answer. It must not fill missing meter, area, feeder, outage, crew, or forecast values from a guess. If the user cannot supply a resolvable location, the Agent may create an escalated run for human investigation; escalated runs cannot be approved.

For a successfully prepared run, the Operations Agent resolves the feeder and gathers its read-only status, nearby complaints, crew availability, applicable procedure, and available forecast/anomaly context. It computes priority in code and returns a draft plan with the `RUN-...` identifier. A run marked `pending_approval` is only a proposal; it does not create a ticket or dispatch a crew.

## 3. Review and approve or reject

Use `Review pending operations runs` to retrieve the current queue, then ask for the evidence and plan for a specific `RUN-...` identifier. To begin a decision, say `Approve RUN-...` or `Reject RUN-...`. The assistant must show which pending run and decision will be submitted and ask for confirmation. Reply exactly `yes` to confirm that prompted decision or `no` to leave the run unchanged. A bare `yes` without an outstanding confirmation must never decide a run.

Before submitting, the assistant rechecks that the run still has `pending_approval` status and submits the decision as the current JWT subject. Only the Operations Agent's decision endpoint may approve or reject. Approval creates at most one ticket. Rejection creates no ticket. A repeated same decision is idempotent; an opposite decision, missing run, or escalated run is rejected.

After approval, the run appears with status `approved` in **Operations → Triage activity → Runs**. The issued ticket is listed in **Operations → Tickets** and is also shown in the run detail and run row. If another user or the Agentic assistant approved it in a different view, use **Refresh** in Runs or Tickets to reload the latest state. The ticket route is `GET /api/v1/tickets`; it requires `operations:use` through the Platform gateway.

## 4. Delete a triage

In **Operations**, select a run and choose **Delete triage**. Confirm the exact run ID in the confirmation panel. Admins and Operators can use this action. Deletion is a soft delete: the run disappears from active run lists and details, while the audit record and any existing ticket remain. Deleting a run never closes or cancels its ticket.

## 5. API reference

These are the gateway routes used by the UI and skills:

- `POST /api/v1/triage` — prepare a run with complaint text and optional `consumer_ref`, `area_text`, `complaint_id`, and `channel`.
- `GET /api/v1/runs?status=pending_approval` — list runs available for review.
- `GET /api/v1/runs/{run_id}` — retrieve evidence, plan, and current state.
- `POST /api/v1/runs/{run_id}/approve` — submit `{ "decision": "approve" | "reject", "approved_by": "<signed-in JWT subject>" }` after confirmation.
- `DELETE /api/v1/runs/{run_id}` — soft-delete from active views; the action is audited.

All API calls require the caller's Bearer token and are rechecked by the Platform gateway. Do not call the Agent container directly from chat code or bypass the gateway.
