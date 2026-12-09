import { useState } from "react";
import { formatLabel, formatStatus } from "../../shared/format";
import { useDecision, useDeleteRun, useRun } from "./api";
import { EmptyState, ErrorState, LoadingState } from "./StateViews";
import type { PriorityComponent, RunDetail, Step } from "./types";

function json(value: unknown): string {
  return JSON.stringify(value, null, 2) ?? "null";
}

function subjectFromToken(): string | null {
  try {
    const token = window.sessionStorage.getItem("gridsense.access_token");
    const payload = token?.split(".")[1];
    if (!payload) return null;
    const base64 = payload.replace(/-/g, "+").replace(/_/g, "/");
    const decoded: unknown = JSON.parse(window.atob(base64.padEnd(Math.ceil(base64.length / 4) * 4, "=")));
    if (decoded && typeof decoded === "object" && "sub" in decoded && typeof decoded.sub === "string") return decoded.sub;
    return null;
  } catch {
    return null;
  }
}

function canDeleteTriage(): boolean {
  try {
    const token = window.sessionStorage.getItem("gridsense.access_token");
    const payload = token?.split(".")[1];
    if (!payload) return false;
    const base64 = payload.replace(/-/g, "+").replace(/_/g, "/");
    const decoded: unknown = JSON.parse(window.atob(base64.padEnd(Math.ceil(base64.length / 4) * 4, "=")));
    if (!decoded || typeof decoded !== "object" || !("role" in decoded)) return false;
    const hasOperations = !("permissions" in decoded) || !Array.isArray(decoded.permissions)
      || decoded.permissions.includes("operations:use");
    return hasOperations && (decoded.role === "admin" || decoded.role === "operator");
  } catch {
    return false;
  }
}

function StatusBadge({ status }: { status: string }) {
  return <span className={`ops-status ops-status-${status}`}>{formatStatus(status)}</span>;
}

function StepRow({ step }: { step: Step }) {
  const result = step.result ?? {};
  const ok = result.ok;
  const degraded = result.degraded === true;
  const note = typeof result.note === "string" ? result.note : null;
  const latency = typeof result.latency_ms === "number" ? result.latency_ms : null;
  const outcome = typeof ok === "boolean" ? (ok ? "ok" : "failed") : "recorded";
  return <li className="ops-step">
    <div className="ops-step-heading"><span className="ops-step-number">{step.step_no}</span><strong>{step.tool}</strong>
      <span className={`ops-outcome ops-outcome-${outcome}`}>{outcome}</span>
      {degraded && <span className="ops-degraded-badge">degraded</span>}
      {latency !== null && <span className="ops-latency">{latency} ms</span>}</div>
    {note && <p className="ops-step-note">{note}</p>}
    <details className="ops-json-details"><summary>Args and result</summary>
      <div className="ops-json-grid"><div><h4>Arguments</h4><pre>{json(step.args)}</pre></div>
        <div><h4>Result</h4><pre>{json(step.result)}</pre></div></div>
    </details>
  </li>;
}

const componentNames: Array<[keyof NonNullable<RunDetail["priority_breakdown"]>["components"], string]> = [
  ["safety_hazard", "Safety hazard"], ["critical_facility", "Critical facility"],
  ["affected_customers", "Affected customers"], ["outage_hours", "Outage hours"],
];

function componentEvidence(component: PriorityComponent): string | null {
  if (typeof component.evidence === "string") return component.evidence;
  if (typeof component.basis === "string") return component.basis;
  if (typeof component.cap_h === "number") return `Capped at ${component.cap_h} hours`;
  return null;
}

function PriorityCard({ detail }: { detail: RunDetail }) {
  const breakdown = detail.priority_breakdown;
  if (!breakdown) return <section className="ops-detail-card"><h3>Priority breakdown</h3><EmptyState>Priority breakdown unavailable.</EmptyState></section>;
  return <section className="ops-detail-card" aria-labelledby="priority-title">
    <div className="ops-card-heading"><h3 id="priority-title">Priority breakdown</h3>
      <strong className="ops-priority-total">{(detail.priority_score ?? breakdown.score).toFixed(3)}</strong></div>
    <div className="ops-component-grid">{componentNames.map(([key, label]) => {
      const component = breakdown.components[key];
      return <article className="ops-component" key={key}><span>{label}</span>
        <strong>{String(component.value)}</strong><small>Weight {component.weight} · contribution {component.contribution}</small>
        {componentEvidence(component) && <small>{componentEvidence(component)}</small>}
      </article>;
    })}</div>
    <p className="ops-formula">{breakdown.formula}</p><p className="ops-order">{breakdown.order}</p>
  </section>;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function CitationsList({ citations }: { citations: unknown }) {
  if (!Array.isArray(citations) || citations.length === 0) return null;
  return <ul className="ops-chip-list">
    {citations.map((item, index) => {
      if (typeof item === "string") return <li key={`${item}-${index}`}>{item}</li>;
      if (isRecord(item)) {
        const doc = typeof item.document === "string" ? item.document : typeof item.doc_id === "string" ? item.doc_id : "Source";
        const version = typeof item.version === "string" ? ` v${item.version}` : "";
        const section = typeof item.section === "string" && item.section ? ` · ${item.section}` : "";
        const page = typeof item.page === "number" || typeof item.page === "string" ? ` · p.${item.page}` : "";
        return <li key={`${doc}-${index}`}><strong>{doc}{version}</strong>{section}{page}</li>;
      }
      return <li key={index}>{String(item)}</li>;
    })}
  </ul>;
}

function PlanCard({ detail }: { detail: RunDetail }) {
  const plan = detail.plan;
  if (!plan) return <section className="ops-detail-card"><h3>Draft plan</h3><EmptyState>No plan is available for this run.</EmptyState></section>;
  const knowledge = isRecord(plan.knowledge) ? plan.knowledge : null;
  const answer = knowledge && typeof knowledge.answer === "string" ? knowledge.answer : null;
  const citations = knowledge?.citations;
  const verifiedProcedure = typeof plan.knowledge === "string" && plan.knowledge !== "unverified - look up the SOP manually";
  return <section className="ops-detail-card" aria-labelledby="plan-title">
    <div className="ops-card-heading"><h3 id="plan-title">Draft plan</h3>
      <span className={`ops-plan-source ops-plan-${plan.plan_source}`}>{plan.plan_source === "llm" ? "LLM draft" : "Template"}</span></div>
    <dl className="ops-plan-fields"><dt>Field ticket</dt><dd>{plan.ticket_text}</dd>
      <dt>Crew recommendation</dt><dd>{plan.crew_recommendation}</dd>
      <dt>Customer message</dt><dd>{plan.customer_message}</dd></dl>
    {plan.flags.length > 0 && <div className="ops-plan-block"><h4>Review flags</h4><ul className="ops-chip-list">{plan.flags.map((flag, index) =>
      <li className="ops-warning-chip" key={`${flag}-${index}`}>{flag}</li>)}</ul></div>}
    {plan.notes.length > 0 && <div className="ops-plan-block"><h4>Notes</h4><ul>{plan.notes.map((note, index) => <li key={`${note}-${index}`}>{note}</li>)}</ul></div>}
    {plan.degraded_tools.length > 0 && <div className="ops-warning ops-plan-block"><strong>Degraded tools</strong>
      <ul>{plan.degraded_tools.map((item) => <li key={item.tool}><strong>{item.tool}:</strong> {item.note}</li>)}</ul></div>}
    <div className="ops-plan-block"><h4>Procedure</h4>
      {answer ? <><p>{answer}</p><CitationsList citations={citations} /></>
        : verifiedProcedure && typeof plan.knowledge === "string" ? <p>{plan.knowledge}</p> : <p>Procedure unverified.</p>}
    </div>
  </section>;
}

function RunDetails({ detail, onDeleted, onDecisionSuccess }: { detail: RunDetail; onDeleted: () => void; onDecisionSuccess: () => void }) {
  const [confirming, setConfirming] = useState<"approve" | "reject" | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [notes, setNotes] = useState("");
  const decision = useDecision();
  const deletion = useDeleteRun();
  const approvedBy = subjectFromToken();
  const mayDelete = canDeleteTriage();
  const canDecide = detail.status === "pending_approval" || detail.status === "escalated";

  function confirmDecision() {
    if (!confirming || !approvedBy) return;
    const body: { decision: "approve" | "reject"; approved_by: string; notes?: string } = {
      decision: confirming, approved_by: approvedBy,
    };
    if (notes.trim()) body.notes = notes.trim();
    decision.mutate({ runId: detail.run_id, body }, { onSuccess: () => { setConfirming(null); setNotes(""); onDecisionSuccess(); } });
  }

  return <div className="ops-run-detail">
    <section className="ops-detail-card ops-run-header">
      <div><span className="ops-eyebrow">Run review</span><h2>{detail.run_id}</h2></div>
      <StatusBadge status={detail.status} />
      <div className="ops-run-priority"><span>Priority</span><strong>{detail.priority_score?.toFixed(3) ?? "—"}</strong></div>
      {detail.status === "escalated" && detail.escalation_reason && <p className="ops-escalation" role="alert">{detail.escalation_reason}</p>}
      {detail.feeder && <div className="ops-feeder-card"><div><span className="ops-eyebrow">Resolved feeder</span>
        <strong>{detail.feeder.feeder_id ?? "Unresolved"}</strong></div><span>{(detail.feeder.confidence * 100).toFixed(0)}% confidence</span>
        <span>Method: {formatLabel(detail.feeder.method)}</span><p>{detail.feeder.reason}</p>
        {detail.feeder.confidence < 1 && <strong className="ops-confirm-feeder">Please confirm this feeder.</strong>}
      </div>}
    </section>

    <section className="ops-detail-card" aria-labelledby="trace-title"><div className="ops-card-heading"><h3 id="trace-title">Step trace</h3>
      <span>{detail.steps.length} steps</span></div>
      {detail.steps.length === 0 ? <EmptyState>No steps recorded.</EmptyState>
        : <ol className="ops-step-list">{[...detail.steps].sort((a, b) => a.step_no - b.step_no).map((step) => <StepRow key={`${step.step_no}-${step.tool}`} step={step} />)}</ol>}
    </section>

    <PriorityCard detail={detail} />
    <PlanCard detail={detail} />

    <section className="ops-detail-card ops-decision-card"><h3>Human decision</h3>
      <p>{approvedBy ? `Approving as ${approvedBy}` : "The operator identity could not be read from the current JWT."}</p>
      {detail.ticket && <p>Ticket {detail.ticket.ticket_id} · {detail.ticket.status}</p>}
      {decision.isError && <ErrorState error={decision.error} />}
      {deletion.isError && <ErrorState error={deletion.error} />}
      <div className="ops-decision-buttons"><button className="ops-button ops-button-primary" type="button"
        disabled={!canDecide || decision.isPending} onClick={() => { decision.reset(); setConfirming("approve"); }}>Approve</button>
        <button className="ops-button ops-button-danger" type="button" disabled={!canDecide || decision.isPending}
          onClick={() => { decision.reset(); setConfirming("reject"); }}>Reject</button></div>
      {!canDecide && <small role="status">{`This run is ${detail.status.replace(/_/g, " ")}. Decisions are available only while a run is pending approval or escalated.`}</small>}
      {detail.status === "escalated" && <small role="status">This run was escalated for human review. You can still approve or reject it, or submit a new triage with more details.</small>}
      {confirming && <div className="ops-confirm-dialog" role="alertdialog" aria-modal="true" aria-labelledby="ops-confirm-title">
        <h4 id="ops-confirm-title">Confirm {confirming === "approve" ? "approval" : "rejection"}</h4>
        <p>Run {detail.run_id} · priority {detail.priority_score?.toFixed(3) ?? "—"} · crew {detail.plan?.crew_recommendation ?? "—"}</p>
        <label>Notes (optional)<textarea rows={3} maxLength={1000} value={notes} onChange={(event) => setNotes(event.target.value)} /></label>
        <div className="ops-decision-buttons"><button className="ops-button ops-button-primary" type="button"
          disabled={decision.isPending || !approvedBy} onClick={confirmDecision}>
          {decision.isPending ? "Sending…" : `Confirm ${confirming}`}</button>
          <button className="ops-button ops-button-subtle" type="button" disabled={decision.isPending}
            onClick={() => setConfirming(null)}>Cancel</button></div>
      </div>}
      {mayDelete && <div className="ops-triage-delete">
        <button className="ops-button ops-button-danger" type="button" disabled={deletion.isPending}
          onClick={() => setConfirmDelete(true)}>{deletion.isPending ? "Deleting…" : "Delete triage"}</button>
        {confirmDelete && <div className="ops-confirm-dialog" role="alertdialog" aria-modal="true" aria-label="Confirm triage deletion">
          <p>Remove {detail.run_id} from active triage views? Its audit history is retained, and any ticket stays open.</p>
          <div className="ops-decision-buttons"><button className="ops-button ops-button-danger" type="button"
            disabled={deletion.isPending} onClick={() => deletion.mutate(detail.run_id, {
              onSuccess: () => { setConfirmDelete(false); onDeleted(); },
            })}>{deletion.isPending ? "Deleting…" : "Confirm delete"}</button>
            <button className="ops-button ops-button-subtle" type="button" disabled={deletion.isPending}
              onClick={() => setConfirmDelete(false)}>Cancel</button></div>
        </div>}
      </div>}
    </section>
  </div>;
}

export default function RunViewer({ runId, onDeleted = () => undefined, onDecisionSuccess = () => undefined }: {
  runId: string | null; onDeleted?: () => void; onDecisionSuccess?: () => void;
}) {
  const query = useRun(runId);
  if (!runId) return <aside className="ops-viewer"><EmptyState>Select or triage a run to review its evidence and plan.</EmptyState></aside>;
  if (query.isPending) return <aside className="ops-viewer"><LoadingState label="Loading run details…" /></aside>;
  if (query.isError) return <aside className="ops-viewer"><ErrorState error={query.error} onRetry={() => void query.refetch()} /></aside>;
  return <aside className="ops-viewer" aria-label={`Run details ${query.data.run_id}`}>
    <RunDetails key={query.data.run_id} detail={query.data} onDeleted={onDeleted} onDecisionSuccess={onDecisionSuccess} />
  </aside>;
}
