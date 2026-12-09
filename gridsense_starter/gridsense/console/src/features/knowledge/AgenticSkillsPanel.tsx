import { useRef, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, apiUpload, type ApiError } from "../../api/client";
import { formatIstDateTime, formatLabel, formatStatus } from "../../shared/format";
import { fetchModelReport } from "./api";
import type { AssistantSkill, ModelReport } from "./types";

type Run = { run_id: string; status: string; priority_score?: number | null; ticket_id?: string | null; plan?: Record<string, unknown> | null };
type DatasetRun = { run_id: string; status: string; duplicate?: boolean; rows_in?: number };
type SignedInUser = { username: string };
export type SkillId = "forecast_assessment" | "anomaly_assessment" | "model_report" | "operations_triage" | "operations_approve" | "csv_ingestion";

const errorMessage = (error: unknown) => (error as ApiError)?.message ?? "The requested skill could not complete.";

function SkillIcon({ skillId }: { skillId: string }) {
  const iconPaths: Record<string, string> = {
    forecast_assessment: "M3 16l4-5 3 2 5-7 3 2M3 20h18",
    anomaly_assessment: "M12 3 2.8 20h18.4L12 3Zm0 6v5m0 3h.01",
    model_report: "M6 3h8l4 4v14H6zM14 3v5h5M9 12h6m-6 4h6",
    operations_triage: "M8 4h8m-7-2h6v4H9zM6 5H4v16h16V5h-2M8 12l2 2 5-5",
    operations_approve: "m5 12 4 4L19 6",
    knowledge_documents: "M5 4h14v16H5zM8 8h8m-8 4h8m-8 4h5",
    csv_ingestion: "M12 15V3m-4 4 4-4 4 4M5 13v7h14v-7",
    knowledge_qa: "M4 5h16v12H9l-5 4zM8 9h8m-8 4h5",
  };

  return <svg className="knowledge-skill-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
    <path d={iconPaths[skillId] ?? "M5 5h14v14H5zM8 12h8"} />
  </svg>;
}

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object") : [];
}

function readable(value: unknown): string {
  if (typeof value === "number") return Number.isFinite(value) ? value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : "not available";
  return typeof value === "string" && value.trim() ? value : "not available";
}

function summarizeForecast(data: Record<string, unknown>): string {
  const items = records(data.items);
  const lines = [`Forecast summary · model ${readable(data.model_version)}`];
  if (typeof data.as_of === "string" && data.as_of) lines.push(`Data timestamp: ${formatIstDateTime(data.as_of)}`);
  lines.push(data.is_stale ? "The forecast is marked stale." : "The forecast is current.");
  if (!items.length) lines.push("There are no forecast summary rows available.");
  for (const item of items) {
    const peakTime = typeof item.peak_ts === "string" ? formatIstDateTime(item.peak_ts) : readable(item.peak_ts);
    lines.push(`• ${readable(item.feeder_id)}: peak ${readable(item.peak_kw)} kW at ${peakTime}; energy ${readable(item.energy_kwh)} kWh`);
  }
  return lines.join("\n");
}

function summarizeAnomalies(data: Record<string, unknown>): string {
  const items = records(data.items);
  const lines = [`Anomaly assessment · model ${readable(data.model_version)}`, `Findings returned: ${items.length}`];
  if (!items.length) lines.push("No ranked findings were returned.");
  for (const item of items) {
    const reasons = Array.isArray(item.reasons) ? item.reasons.join(", ") : "no reason provided";
    const score = typeof item.score === "number" ? `${(item.score * 100).toFixed(1)}%` : readable(item.score);
    const meterId = readable(item.meter_id);
    const feederId = readable(item.feeder_id);
    lines.push(`• ${meterId} (${feederId}, score ${score}): ${reasons}`);
  }
  lines.push("Anomaly scores are inspection signals; they do not prove theft or tampering.");
  return lines.join("\n");
}

function summarizeReport(report: ModelReport): string {
  const forecast = records(report.forecast.items);
  const anomalies = records(report.anomalies.items);
  const lines = ["Forecast and anomaly report", `Forecast model: ${readable(report.forecast.model_version ?? report.forecast_model.model_version ?? report.forecast_model.version)}`,
    `Anomaly model: ${readable(report.anomalies.model_version ?? report.anomaly_model.model_version ?? report.anomaly_model.version)}`];
  if (forecast.length) {
    lines.push("Forecast highlights:");
    for (const item of forecast) {
      const peakTime = typeof item.peak_ts === "string" ? formatIstDateTime(item.peak_ts) : readable(item.peak_ts);
      lines.push(`• ${readable(item.feeder_id)} peak ${readable(item.peak_kw)} kW at ${peakTime}`);
    }
  } else lines.push("Forecast highlights: no summary rows returned.");
  if (anomalies.length) {
    lines.push("Highest ranked anomaly findings:");
    for (const item of anomalies) lines.push(`• ${readable(item.meter_id)} (${readable(item.feeder_id)}, score ${typeof item.score === "number" ? `${(item.score * 100).toFixed(1)}%` : readable(item.score)})`);
  } else lines.push("Anomalies: no ranked findings returned.");
  lines.push(report.caveat);
  return lines.join("\n");
}

function PlanSummary({ plan }: { plan: Record<string, unknown> }) {
  const ticketText = typeof plan.ticket_text === "string" ? plan.ticket_text : null;
  const crew = typeof plan.crew_recommendation === "string" ? plan.crew_recommendation : null;
  const customerMsg = typeof plan.customer_message === "string" ? plan.customer_message : null;
  const flags = Array.isArray(plan.flags) ? plan.flags.filter((f): f is string => typeof f === "string") : [];
  if (!ticketText && !crew && !customerMsg && flags.length === 0) return null;
  return <dl className="ops-plan-fields">
    {ticketText && <><dt>Field ticket</dt><dd>{ticketText}</dd></>}
    {crew && <><dt>Crew recommendation</dt><dd>{crew}</dd></>}
    {customerMsg && <><dt>Customer message</dt><dd>{customerMsg}</dd></>}
    {flags.length > 0 && <><dt>Review flags</dt><dd>{flags.join(", ")}</dd></>}
  </dl>;
}

export function AgenticSkillsPanel({ role, skills, activeSkills, onActiveSkillsChange, onSkillExchange, onOpenDocuments }: {
  role: string;
  skills: AssistantSkill[];
  activeSkills: string[];
  onActiveSkillsChange: (skills: string[]) => void;
  onSkillExchange: (skill: SkillId, userMessage: string, assistantMessage: string) => Promise<void>;
  onOpenDocuments: () => void;
}) {
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [datasetRun, setDatasetRun] = useState<DatasetRun | null>(null);
  const [triageText, setTriageText] = useState("");
  const [area, setArea] = useState("");
  const [triagedRun, setTriagedRun] = useState<Run | null>(null);
  const [reviewRun, setReviewRun] = useState<Run | null>(null);
  const [pendingRuns, setPendingRuns] = useState<Run[]>([]);
  const [confirmDecision, setConfirmDecision] = useState<{ target: "triage" | "review"; decision: "approve" | "reject" } | null>(null);
  const [username, setUsername] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function choose(skill: AssistantSkill) {
    const isActive = activeSkills.includes(skill.id);
    if (skill.id === "csv_ingestion") {
      onActiveSkillsChange(isActive ? [] : [skill.id]);
    } else if (isActive) {
      onActiveSkillsChange(activeSkills.filter((id) => id !== skill.id));
    } else if (activeSkills.includes("csv_ingestion")) {
      onActiveSkillsChange([skill.id]);
    } else {
      onActiveSkillsChange([...activeSkills, skill.id]);
    }
    setError("");
  }

  async function assess(path: string, skill: "forecast_assessment" | "anomaly_assessment") {
    setBusy(true); setError("");
    try {
      const data = await apiGet<Record<string, unknown>>(path);
      const text = skill === "forecast_assessment" ? summarizeForecast(data) : summarizeAnomalies(data);
      await onSkillExchange(skill, skill === "forecast_assessment" ? "Assess the current forecast" : "Assess the latest anomalies", text);
    }
    catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }

  async function generateReport() {
    setBusy(true); setError("");
    try {
      const report = await fetchModelReport();
      await onSkillExchange("model_report", "Generate a forecast and anomaly report", summarizeReport(report));
    }
    catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }

  async function uploadDataset(event: FormEvent) {
    event.preventDefault(); if (!file) return;
    setBusy(true); setError(""); setDatasetRun(null);
    try {
      const result = await apiUpload<DatasetRun>("/api/v1/platform/datasets", file);
      setDatasetRun(result);
      const duplicate = result.duplicate ? " This file was already uploaded, so the existing run was reused." : "";
      await onSkillExchange("csv_ingestion", `Upload ${file.name} to the training data pipeline`,
        `The dataset was accepted. Run ${result.run_id} is ${result.status}.${duplicate}${result.rows_in == null ? "" : ` Rows received: ${result.rows_in}.`}`);
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }

  function invalidateOperations() {
    void queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
    void queryClient.invalidateQueries({ queryKey: ["agent-complaints"] });
    void queryClient.invalidateQueries({ queryKey: ["agent-tickets"] });
  }

  async function prepareTriage(event: FormEvent) {
    event.preventDefault(); if (!triageText.trim()) return;
    setBusy(true); setError(""); setTriagedRun(null);
    try {
      const me = await apiGet<SignedInUser>("/api/v1/auth/me");
      setUsername(me.username);
      const nextRun = await apiPost<Run>("/api/v1/triage", { text: triageText.trim(), area_text: area.trim() || null, channel: "assistant" });
      setTriagedRun(nextRun);
      const submittedText = triageText.trim();
      setTriageText("");
      setArea("");
      invalidateOperations();
      await onSkillExchange("operations_triage", `Prepare triage for: ${submittedText}`, `Triage run ${nextRun.run_id} is ${formatStatus(nextRun.status)}.${nextRun.priority_score == null ? "" : ` Priority score: ${nextRun.priority_score.toFixed(2)}.`} Review the run before making a decision.`);
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }

  async function decide(target: "triage" | "review", decision: "approve" | "reject") {
    const activeRun = target === "triage" ? triagedRun : reviewRun;
    if (!activeRun || !username) return;
    setBusy(true); setError("");
    try {
      const nextRun = await apiPost<Run>(`/api/v1/runs/${encodeURIComponent(activeRun.run_id)}/approve`, {
        decision, approved_by: username, notes: "Reviewed in GridSense Agentic Assistant",
      });
      if (target === "triage") setTriagedRun(nextRun);
      else setReviewRun(nextRun);
      setPendingRuns((current) => current.filter((item) => item.run_id !== activeRun.run_id));
      invalidateOperations();
      const message = decision === "approve"
        ? `Run ${activeRun.run_id} was approved. ${nextRun.ticket_id ? `Ticket ${nextRun.ticket_id} was created.` : "The Agent service recorded the approval."}`
        : `Run ${activeRun.run_id} was rejected. The decision was recorded by the Agent service.`;
      await onSkillExchange("operations_approve", `${decision === "approve" ? "Approve" : "Reject"} operations run ${activeRun.run_id}`, message);
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }

  return <section className="knowledge-card" aria-label="Agentic skills">
    <div className="knowledge-card-header"><div><h2>Agentic skills · {formatLabel(role)}</h2>
      <p>Skills come from your account permissions. Each action calls a named GridSense API.</p></div></div>
    <div className="knowledge-citation-chips">
      {skills.map((skill) => <button type="button" key={skill.id}
        className={activeSkills.includes(skill.id) ? "knowledge-citation-chip knowledge-skill-chip active" : "knowledge-citation-chip knowledge-skill-chip"}
        aria-pressed={activeSkills.includes(skill.id)} onClick={() => choose(skill)}>
        <SkillIcon skillId={skill.id} />
        <span>{skill.label} · {skill.mode.replace(/_/g, " ")}</span>
      </button>)}
    </div>
    <p className="knowledge-muted">{activeSkills.length
      ? `Active in chat: ${activeSkills.map((id) => skills.find((item) => item.id === id)?.label ?? id).join(" + ")}`
      : "Choose one or more skills to add live GridSense context to chat. Toggle them on or off at any time."}</p>

    {activeSkills.includes("knowledge_qa") && <div className="knowledge-skill-action">
      <p>Knowledge Q&amp;A is active. Ask a GridSense or procedure question in chat for cited answers.</p>
    </div>}

    {activeSkills.includes("forecast_assessment") && <div className="knowledge-skill-action">
      <p>Read the current forecast summary and model version from the Forecast API.</p>
      <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => void assess("/api/v1/forecast/summary", "forecast_assessment")}>Assess all feeders</button>
    </div>}
    {activeSkills.includes("knowledge_documents") && <div className="knowledge-skill-action">
      <p>Browse indexed GridSense documents and their version history.</p>
      <button type="button" className="knowledge-btn-secondary" onClick={onOpenDocuments}>Open document corpus</button>
    </div>}
    {activeSkills.includes("anomaly_assessment") && <div className="knowledge-skill-action">
      <p>Ask for one feeder, meter, date range, top count, or all ranked anomalies in chat.</p>
      <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => void assess("/api/v1/anomalies?top_k=40", "anomaly_assessment")}>Load inspection capacity (40)</button>
    </div>}
    {activeSkills.includes("model_report") && <div className="knowledge-skill-action">
      <p>Generate a report with live forecast and anomaly outputs and both model versions.</p>
      <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => void generateReport()}>Generate model report</button>
    </div>}
    {activeSkills.includes("csv_ingestion") && <div className="knowledge-skill-action">
      <p>Upload a meter readings CSV to Bronze. The platform validates the filename, deduplicates content, and queues challenger training in Silver.</p>
      <form className="knowledge-ingest-form" onSubmit={(event) => void uploadDataset(event)}>
        <label>Meter readings CSV or gzip CSV
          <input ref={fileInputRef} type="file" accept=".csv,.gz" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
        </label>
        <button type="submit" className="knowledge-btn-primary" disabled={!file || busy}>{busy ? "Uploading…" : "Upload and train challenger"}</button>
      </form>
      <small>Filename must start with <code>meter_readings_raw_</code>. Maximum size: 50 MiB.</small>
      {datasetRun && <p role="status">Dataset run {datasetRun.run_id}: {datasetRun.status}{datasetRun.duplicate ? " (existing upload)" : ""}</p>}
    </div>}
    {activeSkills.includes("operations_triage") && <div className="knowledge-skill-action">
      <p>Prepare an operations run. Any ticket creation requires a separate human decision.</p>
      <form className="knowledge-ingest-form" onSubmit={(event) => void prepareTriage(event)}>
        <label>Complaint or operational issue<textarea value={triageText} maxLength={2000} required onChange={(event) => setTriageText(event.target.value)} /></label>
        <label>Area (optional)<input value={area} maxLength={120} onChange={(event) => setArea(event.target.value)} /></label>
        <button type="submit" className="knowledge-btn-primary" disabled={busy || !triageText.trim()}>Prepare triage</button>
      </form>
      {triagedRun && <div className="knowledge-confirm-box" role="status"><strong>Run {triagedRun.run_id}</strong> · {formatStatus(triagedRun.status)}
        {triagedRun.priority_score != null && <span> · priority {triagedRun.priority_score.toFixed(2)}</span>}
        {triagedRun.status === "pending_approval" && skills.some((skill) => skill.id === "operations_approve") && (
          confirmDecision?.target === "triage" ? (
            <div className="knowledge-confirm-actions" role="alertdialog" aria-label="Confirm operations decision">
              <span>
                {confirmDecision.decision === "approve"
                  ? `Confirm approving run ${triagedRun.run_id} and creating an operational ticket?`
                  : `Confirm rejecting run ${triagedRun.run_id}?`}
              </span>
              <button type="button" className="knowledge-btn-primary" disabled={busy}
                onClick={() => { const d = confirmDecision.decision; setConfirmDecision(null); void decide("triage", d); }}>
                {busy ? "Submitting…" : `Confirm ${confirmDecision.decision}`}
              </button>
              <button type="button" className="knowledge-btn-secondary" disabled={busy}
                onClick={() => setConfirmDecision(null)}>Cancel</button>
            </div>
          ) : (
            <div className="knowledge-confirm-actions">
              <button type="button" className="knowledge-btn-primary" disabled={busy} onClick={() => setConfirmDecision({ target: "triage", decision: "approve" })}>Approve and create ticket</button>
              <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => setConfirmDecision({ target: "triage", decision: "reject" })}>Reject run</button>
            </div>
          )
        )}
        {triagedRun.ticket_id && <p>Created ticket {triagedRun.ticket_id}</p>}
      </div>}
    </div>}
    {activeSkills.includes("operations_approve") && <div className="knowledge-skill-action">
      <p>Load pending runs to review them. A decision is only submitted after you press Approve or Reject.</p>
      <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={async () => {
        setBusy(true); setError("");
        try {
          const [pending, me] = await Promise.all([
            apiGet<{items: Run[]}>("/api/v1/runs?status=pending_approval"),
            apiGet<SignedInUser>("/api/v1/auth/me"),
          ]);
          setPendingRuns(pending.items); setUsername(me.username); setReviewRun(null);
        } catch (cause) { setError(errorMessage(cause)); }
        finally { setBusy(false); }
      }}>Load pending runs</button>
      {pendingRuns.map((item) => <button key={item.run_id} type="button" className="knowledge-citation-chip"
        disabled={busy} onClick={async () => {
          setBusy(true); setError("");
          try { setReviewRun(await apiGet<Run>(`/api/v1/runs/${encodeURIComponent(item.run_id)}`)); }
          catch (cause) { setError(errorMessage(cause)); }
          finally { setBusy(false); }
        }}>{item.run_id} · {formatStatus(item.status)} · priority {item.priority_score ?? "unknown"}</button>)}
      {reviewRun && <div className="knowledge-confirm-box">
        <strong>Review run {reviewRun.run_id}</strong><p>Status: {formatStatus(reviewRun.status)}</p>
        {reviewRun.plan && <PlanSummary plan={reviewRun.plan} />}
        {reviewRun.status === "pending_approval" && (confirmDecision?.target === "review" ? <div className="knowledge-confirm-actions" role="alertdialog" aria-label="Confirm operations decision">
          <span>{confirmDecision.decision === "approve" ? `Confirm approving run ${reviewRun.run_id} and creating a ticket?` : `Confirm rejecting run ${reviewRun.run_id}?`}</span>
          <button type="button" className="knowledge-btn-primary" disabled={busy} onClick={() => { const decision = confirmDecision.decision; setConfirmDecision(null); void decide("review", decision); }}>Confirm {confirmDecision.decision}</button>
          <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => setConfirmDecision(null)}>Cancel</button>
        </div> : <div className="knowledge-confirm-actions">
          <button type="button" className="knowledge-btn-primary" disabled={busy} onClick={() => setConfirmDecision({ target: "review", decision: "approve" })}>Approve and create ticket</button>
          <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => setConfirmDecision({ target: "review", decision: "reject" })}>Reject run</button>
        </div>)}
        {reviewRun.ticket_id && <p>Created ticket {reviewRun.ticket_id}</p>}
      </div>}
    </div>}
    {error && <p className="knowledge-refusal-reason" role="alert">{error}</p>}
  </section>;
}
