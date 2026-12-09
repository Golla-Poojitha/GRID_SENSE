import { useState, type FormEvent } from "react";
import { formatStatus } from "../../shared/format";
import { RichText } from "../../shared/RichText";
import { useBriefing, useComplaints, useDeleteRun, useRuns, useTickets, useTriage } from "./api";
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
  return <span className={`ops-status ops-status-${status ?? "none"}`}>{formatStatus(status, "Not triaged")}</span>;
}

function displayTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
  }).format(date);
}

function InboxRow({
  item,
  busy,
  deleting,
  confirmingDelete,
  onTriage,
  onRequestDelete,
  onConfirmDelete,
  onCancelDelete,
}: {
  item: ComplaintItem;
  busy: boolean;
  deleting: boolean;
  confirmingDelete: boolean;
  onTriage: (item: ComplaintItem) => void;
  onRequestDelete: (runId: string) => void;
  onConfirmDelete: (runId: string) => void;
  onCancelDelete: () => void;
}) {
  const isApproved = item.run_status === "approved" && Boolean(item.run_id);
  return <tr>
    <td><strong>{item.complaint_id}</strong></td>
    <td>{displayTime(item.received_ts)}</td>
    <td>{item.channel ?? "—"}</td>
    <td>{item.area_text ?? "—"}</td>
    <td className="ops-complaint-text">{item.text}</td>
    <td><StatusBadge status={item.run_status} /></td>
    <td>
      {isApproved && item.run_id ? (
        confirmingDelete ? (
          <div className="ops-decision-buttons" role="alertdialog" aria-label={`Confirm deleting triage ${item.run_id}`}>
            <button className="ops-button ops-button-danger" type="button" disabled={deleting}
              onClick={() => onConfirmDelete(item.run_id!)}>{deleting ? "Deleting…" : "Confirm"}</button>
            <button className="ops-button ops-button-subtle" type="button" disabled={deleting}
              onClick={onCancelDelete}>Cancel</button>
          </div>
        ) : (
          <button className="ops-button ops-button-danger" type="button" disabled={deleting}
            onClick={() => onRequestDelete(item.run_id!)}>Delete</button>
        )
      ) : (
        <button className="ops-button ops-button-primary" type="button" disabled={busy}
          onClick={() => onTriage(item)}>{busy ? "Starting…" : "Triage"}</button>
      )}
    </td>
  </tr>;
}

function ComplaintInbox({ onOpenRun, onRunDeleted }: { onOpenRun: (runId: string) => void; onRunDeleted: (runId: string) => void }) {
  const [offset, setOffset] = useState(0);
  const query = useComplaints(PAGE_SIZE, offset);
  const triage = useTriage();
  const deleteRun = useDeleteRun();
  const [confirmDeleteRunId, setConfirmDeleteRunId] = useState<string | null>(null);
  const [newText, setNewText] = useState("");
  const [consumerRef, setConsumerRef] = useState("");
  const [areaText, setAreaText] = useState("");
  const [channel, setChannel] = useState("");

  function startTriage(item: ComplaintItem) {
    triage.mutate({ complaint_id: item.complaint_id, text: item.text, consumer_ref: item.consumer_ref,
      area_text: item.area_text, channel: item.channel }, { onSuccess: (run) => onOpenRun(run.run_id) });
  }

  function confirmDelete(runId: string) {
    deleteRun.mutate(runId, {
      onSuccess: () => {
        setConfirmDeleteRunId(null);
        onRunDeleted(runId);
      },
    });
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
        busy={triage.isPending}
        deleting={deleteRun.isPending}
        confirmingDelete={Boolean(item.run_id && confirmDeleteRunId === item.run_id)}
        onTriage={startTriage}
        onRequestDelete={setConfirmDeleteRunId}
        onConfirmDelete={confirmDelete}
        onCancelDelete={() => setConfirmDeleteRunId(null)} />)}</tbody></table></div>
      <div className="ops-pagination"><button className="ops-button ops-button-subtle" type="button" disabled={offset === 0}
        onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</button>
        <span>Showing {offset + 1}–{Math.min(offset + query.data.items.length, query.data.total)} of {query.data.total}</span>
        <button className="ops-button ops-button-subtle" type="button" disabled={offset + PAGE_SIZE >= query.data.total}
          onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button></div>
    </>}
    {triage.isError && <ErrorState error={triage.error} />}
    {deleteRun.isError && <ErrorState error={deleteRun.error} />}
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

function RunsList({ selectedRunId, status, onStatusChange, onSelect }: {
  selectedRunId: string | null; status: RunStatus | "all";
  onStatusChange: (status: RunStatus | "all") => void; onSelect: (id: string) => void;
}) {
  const query = useRuns(status);
  const runs = [...(query.data?.items ?? [])].sort((a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? ""));
  return <section className="ops-panel" aria-labelledby="runs-heading">
    <div className="ops-panel-heading"><div><span className="ops-eyebrow">Triage activity</span><h2 id="runs-heading">Runs</h2></div>
      <button className="ops-button ops-button-subtle" type="button" disabled={query.isFetching}
        onClick={() => void query.refetch()}>{query.isFetching ? "Refreshing…" : "Refresh"}</button>
      <label className="ops-filter">Status <select value={status} onChange={(event) => onStatusChange(event.target.value as RunStatus | "all")}>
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

function TicketsList({ onOpenRun }: { onOpenRun: (id: string) => void }) {
  const query = useTickets();
  const tickets = query.data?.items ?? [];
  return <section className="ops-panel" aria-labelledby="tickets-heading">
    <div className="ops-panel-heading"><div><span className="ops-eyebrow">Approved work</span><h2 id="tickets-heading">Tickets</h2></div>
      <span className="ops-muted">{query.data ? `${tickets.length} tickets` : ""}</span>
      <button className="ops-button ops-button-subtle" type="button" disabled={query.isFetching}
        onClick={() => void query.refetch()}>{query.isFetching ? "Refreshing…" : "Refresh"}</button></div>
    {query.isPending && <LoadingState label="Loading tickets…" />}
    {query.isError && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
    {query.isSuccess && tickets.length === 0 && <EmptyState>Tickets appear here after a triage is approved.</EmptyState>}
    {query.isSuccess && tickets.length > 0 && <div className="ops-table-scroll"><table className="ops-table">
      <thead><tr><th>Ticket</th><th>Run</th><th>Status</th><th>Priority</th><th>Approved by</th><th>Created</th></tr></thead>
      <tbody>{tickets.map((ticket) => <tr key={ticket.ticket_id}><td><strong>{ticket.ticket_id}</strong></td>
        <td>{ticket.run_available ? <button className="ops-link-button" type="button" onClick={() => onOpenRun(ticket.run_id)}>{ticket.run_id}</button> : ticket.run_id}</td>
        <td><StatusBadge status={ticket.status} /></td><td>{ticket.priority?.toFixed(3) ?? "—"}</td>
        <td>{ticket.approved_by}</td><td>{displayTime(ticket.created_at)}</td></tr>)}</tbody>
    </table></div>}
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
      <RichText text={briefing.data.text} /><div className="ops-source-list"><strong>Sources</strong>
        {briefing.data.sources.length ? briefing.data.sources.map((source) => <span key={source}>{source}</span>) : <span>None available</span>}</div>
    </div>}
  </section>;
}

export default function OperationsConsole() {
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [runStatus, setRunStatus] = useState<RunStatus | "all">("all");
  return <main className="ops-page">
    <header className="ops-page-heading"><div><span className="ops-eyebrow">Control room</span><h1>Operations</h1>
      <p>Review complaint triage, evidence, and draft plans before approving work.</p></div></header>
    <BriefingPanel />
    <div className="ops-workspace">
      <div className="ops-left-column"><ComplaintInbox onOpenRun={setSelectedRunId} onRunDeleted={(runId) => setSelectedRunId((current) => (current === runId ? null : current))} />
        <RunsList selectedRunId={selectedRunId} status={runStatus} onStatusChange={setRunStatus} onSelect={setSelectedRunId} />
        <TicketsList onOpenRun={setSelectedRunId} /></div>
      <RunViewer runId={selectedRunId} onDeleted={() => setSelectedRunId(null)} onDecisionSuccess={() => setRunStatus("all")} />
    </div>
  </main>;
}
