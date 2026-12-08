import { useState, type FormEvent } from "react";
import { useBriefing, useComplaints, useRuns, useTriage } from "./api";
import RunViewer from "./RunViewer";
import { EmptyState, ErrorState, LoadingState } from "./StateViews";
import type { ComplaintItem, Run, RunStatus } from "./types";
import "./operations.css";

const PAGE_SIZE = 10;
const filters: Array<{ label: string; value: RunStatus | "all" }> = [
  { label: "All", value: "all" },
  { label: "Pending approval", value: "pending_approval" },
  { label: "Escalated", value: "escalated" },
  { label: "Approved", value: "approved" },
  { label: "Rejected", value: "rejected" },
];

function StatusBadge({ status }: { status: string | null | undefined }) {
  return <span className={`ops-status ops-status-${status ?? "none"}`}>{status ?? "Not triaged"}</span>;
}

function displayTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
  }).format(date);
}

function InboxRow({ item, busy, onTriage }: { item: ComplaintItem; busy: boolean; onTriage: (item: ComplaintItem) => void }) {
  return <tr>
    <td><strong>{item.complaint_id}</strong></td>
    <td>{displayTime(item.received_ts)}</td>
    <td>{item.channel ?? "—"}</td>
    <td>{item.area_text ?? "—"}</td>
    <td className="ops-complaint-text">{item.text}</td>
    <td><StatusBadge status={item.run_status} /></td>
    <td><button className="ops-button ops-button-primary" type="button" disabled={busy}
      onClick={() => onTriage(item)}>{busy ? "Starting…" : "Triage"}</button></td>
  </tr>;
}

function ComplaintInbox({ onOpenRun }: { onOpenRun: (runId: string) => void }) {
  const [offset, setOffset] = useState(0);
  const query = useComplaints(PAGE_SIZE, offset);
  const triage = useTriage();
  const [newText, setNewText] = useState("");
  const [consumerRef, setConsumerRef] = useState("");
  const [areaText, setAreaText] = useState("");
  const [channel, setChannel] = useState("");

  function startTriage(item: ComplaintItem) {
    triage.mutate({ complaint_id: item.complaint_id, text: item.text, consumer_ref: item.consumer_ref,
      area_text: item.area_text, channel: item.channel }, { onSuccess: (run) => onOpenRun(run.run_id) });
  }

  function submitNew(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    triage.mutate({ text: newText.trim(), consumer_ref: consumerRef.trim() || undefined,
      area_text: areaText.trim() || undefined, channel: channel.trim() || undefined }, {
      onSuccess: (run) => {
        setNewText(""); setConsumerRef(""); setAreaText(""); setChannel("");
        onOpenRun(run.run_id);
      },
    });
  }

  return <section className="ops-panel" aria-labelledby="inbox-heading">
    <div className="ops-panel-heading"><div><span className="ops-eyebrow">Incoming reports</span><h2 id="inbox-heading">Complaint inbox</h2></div>
      <span className="ops-muted">{query.data ? `${query.data.total} complaints` : ""}</span></div>
    {query.isPending && <LoadingState label="Loading complaints…" />}
    {query.isError && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
    {query.isSuccess && query.data.items.length === 0 && <EmptyState>There are no complaints on this page.</EmptyState>}
    {query.isSuccess && query.data.items.length > 0 && <>
      <div className="ops-table-scroll"><table className="ops-table"><thead><tr>
        <th>Complaint</th><th>Received</th><th>Channel</th><th>Area</th><th>Text</th><th>Run status</th><th>Action</th>
      </tr></thead><tbody>{query.data.items.map((item) => <InboxRow key={item.complaint_id} item={item}
        busy={triage.isPending} onTriage={startTriage} />)}</tbody></table></div>
      <div className="ops-pagination"><button className="ops-button ops-button-subtle" type="button" disabled={offset === 0}
        onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</button>
        <span>Showing {offset + 1}–{Math.min(offset + query.data.items.length, query.data.total)} of {query.data.total}</span>
        <button className="ops-button ops-button-subtle" type="button" disabled={offset + PAGE_SIZE >= query.data.total}
          onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button></div>
    </>}
    {triage.isError && <ErrorState error={triage.error} />}
    <details className="ops-new-complaint"><summary>New complaint</summary>
      <form onSubmit={submitNew} className="ops-form">
        <label>Complaint text <textarea required minLength={1} maxLength={2000} rows={3} value={newText}
          onChange={(event) => setNewText(event.target.value)} /></label>
        <div className="ops-form-grid">
          <label>Consumer reference <input maxLength={20} value={consumerRef} onChange={(event) => setConsumerRef(event.target.value)} /></label>
          <label>Area <input maxLength={120} value={areaText} onChange={(event) => setAreaText(event.target.value)} /></label>
          <label>Channel <input maxLength={30} value={channel} onChange={(event) => setChannel(event.target.value)} /></label>
        </div>
        <button className="ops-button ops-button-primary" type="submit" disabled={triage.isPending}>
          {triage.isPending ? "Starting triage…" : "Start triage"}</button>
      </form>
    </details>
  </section>;
}

function RunsList({ selectedRunId, onSelect }: { selectedRunId: string | null; onSelect: (id: string) => void }) {
  const [status, setStatus] = useState<RunStatus | "all">("all");
  const query = useRuns(status);
  const runs = [...(query.data?.items ?? [])].sort((a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? ""));
  return <section className="ops-panel" aria-labelledby="runs-heading">
    <div className="ops-panel-heading"><div><span className="ops-eyebrow">Triage activity</span><h2 id="runs-heading">Runs</h2></div>
      <label className="ops-filter">Status <select value={status} onChange={(event) => setStatus(event.target.value as RunStatus | "all")}>
        {filters.map((filter) => <option key={filter.value} value={filter.value}>{filter.label}</option>)}
      </select></label></div>
    {query.isPending && <LoadingState label="Loading runs…" />}
    {query.isError && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
    {query.isSuccess && runs.length === 0 && <EmptyState>No runs yet.</EmptyState>}
    {query.isSuccess && runs.length > 0 && <div className="ops-run-list">{runs.map((run: Run) => <button key={run.run_id}
      type="button" className={`ops-run-row ${selectedRunId === run.run_id ? "ops-run-selected" : ""}`}
      onClick={() => onSelect(run.run_id)}>
      <span className="ops-run-id">{run.run_id}</span><StatusBadge status={run.status} />
      <span>Priority <strong>{run.priority_score?.toFixed(3) ?? "—"}</strong></span>
      {run.ticket_id && <span>Ticket <strong>{run.ticket_id}</strong></span>}
      {run.escalation_reason && <span className="ops-escalation-inline">{run.escalation_reason}</span>}
    </button>)}</div>}
  </section>;
}

function BriefingPanel() {
  const briefing = useBriefing();
  return <section className="ops-panel ops-briefing" aria-labelledby="briefing-heading">
    <div className="ops-panel-heading"><div><span className="ops-eyebrow">Shift overview</span><h2 id="briefing-heading">Morning briefing</h2></div>
      <button type="button" className="ops-button ops-button-primary" disabled={briefing.isPending}
        onClick={() => briefing.mutate()}>{briefing.isPending ? "Generating…" : "Generate briefing"}</button></div>
    {briefing.isIdle && <EmptyState>Generate a briefing to see the latest operational summary.</EmptyState>}
    {briefing.isPending && <LoadingState label="Generating briefing…" />}
    {briefing.isError && <ErrorState error={briefing.error} />}
    {briefing.isSuccess && <div className="ops-briefing-content">
      {briefing.data.degraded.length > 0 && <div className="ops-warning" role="status"><strong>Degraded sources</strong>
        <ul>{briefing.data.degraded.map((source) => <li key={source}>{source}</li>)}</ul></div>}
      <p>{briefing.data.text}</p><div className="ops-source-list"><strong>Sources</strong>
        {briefing.data.sources.length ? briefing.data.sources.map((source) => <span key={source}>{source}</span>) : <span>None available</span>}</div>
    </div>}
  </section>;
}

export default function OperationsConsole() {
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  return <main className="ops-page">
    <header className="ops-page-heading"><div><span className="ops-eyebrow">Control room</span><h1>Operations</h1>
      <p>Review complaint triage, evidence, and draft plans before approving work.</p></div></header>
    <BriefingPanel />
    <div className="ops-workspace">
      <div className="ops-left-column"><ComplaintInbox onOpenRun={setSelectedRunId} />
        <RunsList selectedRunId={selectedRunId} onSelect={setSelectedRunId} /></div>
      <RunViewer runId={selectedRunId} />
    </div>
  </main>;
}
