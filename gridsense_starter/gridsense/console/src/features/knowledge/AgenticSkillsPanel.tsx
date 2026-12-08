import { useState, type FormEvent } from "react";
import { apiGet, apiPost, apiUpload, type ApiError } from "../../api/client";
import { fetchModelReport } from "./api";
import type { AssistantSkill, ModelReport } from "./types";

type Run = { run_id: string; status: string; priority_score?: number | null; ticket_id?: string | null };
type DatasetRun = { run_id: string; status: string; duplicate?: boolean; rows_in?: number };
type SignedInUser = { username: string };
export type SkillId = "forecast_assessment" | "anomaly_assessment" | "model_report" | "operations_triage" | "operations_approve" | "csv_ingestion";

const errorMessage = (error: unknown) => (error as ApiError)?.message ?? "The requested skill could not complete.";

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
  if (data.as_of) lines.push(`Data timestamp: ${readable(data.as_of)}`);
  lines.push(data.is_stale ? "The forecast is marked stale." : "The forecast is current.");
  if (!items.length) lines.push("There are no forecast summary rows available.");
  for (const item of items.slice(0, 5)) {
    lines.push(`• ${readable(item.feeder_id)}: peak ${readable(item.peak_kw)} kW at ${readable(item.peak_ts)}; energy ${readable(item.energy_kwh)} kWh`);
  }
  return lines.join("\n");
}

function summarizeAnomalies(data: Record<string, unknown>): string {
  const items = records(data.items);
  const lines = [`Anomaly assessment · model ${readable(data.model_version)}`, `Findings returned: ${items.length}`];
  if (!items.length) lines.push("No ranked findings were returned.");
  for (const item of items.slice(0, 5)) {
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
    for (const item of forecast.slice(0, 3)) lines.push(`• ${readable(item.feeder_id)} peak ${readable(item.peak_kw)} kW at ${readable(item.peak_ts)}`);
  } else lines.push("Forecast highlights: no summary rows returned.");
  if (anomalies.length) {
    lines.push("Highest ranked anomaly findings:");
    for (const item of anomalies.slice(0, 5)) lines.push(`• ${readable(item.meter_id)} (${readable(item.feeder_id)}, score ${typeof item.score === "number" ? `${(item.score * 100).toFixed(1)}%` : readable(item.score)})`);
  } else lines.push("Anomalies: no ranked findings returned.");
  lines.push(report.caveat);
  return lines.join("\n");
}

export function AgenticSkillsPanel({ role, skills, onSkillExchange, onOpenDocuments }: {
  role: string;
  skills: AssistantSkill[];
  onSkillExchange: (skill: SkillId, userMessage: string, assistantMessage: string) => Promise<void>;
  onOpenDocuments: () => void;
}) {
  const [selected, setSelected] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [datasetRun, setDatasetRun] = useState<DatasetRun | null>(null);
  const [triageText, setTriageText] = useState("");
  const [area, setArea] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [confirmDecision, setConfirmDecision] = useState<"approve" | "reject" | null>(null);
  const [username, setUsername] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function choose(skill: AssistantSkill) {
    setSelected((current) => current === skill.id ? "" : skill.id);
    setError("");
  }

  async function assess(path: string) {
    setBusy(true); setError("");
    try {
      const data = await apiGet<Record<string, unknown>>(path);
      const skill = selected as "forecast_assessment" | "anomaly_assessment";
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
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }

  async function prepareTriage(event: FormEvent) {
    event.preventDefault(); if (!triageText.trim()) return;
    setBusy(true); setError(""); setRun(null);
    try {
      const me = await apiGet<SignedInUser>("/api/v1/auth/me");
      setUsername(me.username);
      const nextRun = await apiPost<Run>("/api/v1/triage", { text: triageText.trim(), area_text: area.trim() || null, channel: "assistant" });
      setRun(nextRun);
      await onSkillExchange("operations_triage", `Prepare triage for: ${triageText.trim()}`, `Triage run ${nextRun.run_id} is ${nextRun.status}.${nextRun.priority_score == null ? "" : ` Priority score: ${nextRun.priority_score.toFixed(2)}.`} Review the run before making a decision.`);
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }

  async function decide(decision: "approve" | "reject") {
    if (!run || !username) return;
    setBusy(true); setError("");
    try {
      const nextRun = await apiPost<Run>(`/api/v1/runs/${encodeURIComponent(run.run_id)}/approve`, {
        decision, approved_by: username, notes: "Reviewed in GridSense Agentic Assistant",
      });
      setRun(nextRun);
      const message = decision === "approve"
        ? `Run ${run.run_id} was approved. ${nextRun.ticket_id ? `Ticket ${nextRun.ticket_id} was created.` : "The Agent service recorded the approval."}`
        : `Run ${run.run_id} was rejected. The decision was recorded by the Agent service.`;
      await onSkillExchange("operations_approve", `${decision === "approve" ? "Approve" : "Reject"} operations run ${run.run_id}`, message);
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }

  return <section className="knowledge-card" aria-label="Agentic skills">
    <div className="knowledge-card-header"><div><h2>Agentic skills · {role}</h2>
      <p>Skills come from your account permissions. Each action calls a named GridSense API.</p></div></div>
    <div className="knowledge-citation-chips">
      {skills.map((skill) => <button type="button" key={skill.id}
        className={selected === skill.id ? "knowledge-citation-chip active" : "knowledge-citation-chip"}
        aria-pressed={selected === skill.id} onClick={() => choose(skill)}>
        {skill.label} · {skill.mode.replace(/_/g, " ")}
      </button>)}
    </div>

    {selected === "forecast_assessment" && <div className="knowledge-skill-action">
      <p>Read the current forecast summary and model version from the Forecast API.</p>
      <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => void assess("/api/v1/forecast/summary")}>Assess forecast</button>
    </div>}
    {selected === "knowledge_documents" && <div className="knowledge-skill-action">
      <p>Browse indexed GridSense documents and their version history.</p>
      <button type="button" className="knowledge-btn-secondary" onClick={onOpenDocuments}>Open document corpus</button>
    </div>}
    {selected === "anomaly_assessment" && <div className="knowledge-skill-action">
      <p>Read the highest ranked anomaly findings from the Anomaly API.</p>
      <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => void assess("/api/v1/anomalies?top_k=10")}>Assess anomalies</button>
    </div>}
    {selected === "model_report" && <div className="knowledge-skill-action">
      <p>Generate a report with live forecast and anomaly outputs and both model versions.</p>
      <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => void generateReport()}>Generate model report</button>
    </div>}
    {selected === "csv_ingestion" && <div className="knowledge-skill-action">
      <p>Upload a meter readings CSV to Bronze. The platform validates the filename, deduplicates content, and queues challenger training in Silver.</p>
      <form className="knowledge-ingest-form" onSubmit={(event) => void uploadDataset(event)}>
        <label>Meter readings CSV or gzip CSV
          <input type="file" accept=".csv,.gz" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
        </label>
        <button type="submit" className="knowledge-btn-primary" disabled={!file || busy}>{busy ? "Uploading…" : "Upload and train challenger"}</button>
      </form>
      <small>Filename must start with <code>meter_readings_raw_</code>. Maximum size: 50 MiB.</small>
      {datasetRun && <p role="status">Dataset run {datasetRun.run_id}: {datasetRun.status}{datasetRun.duplicate ? " (existing upload)" : ""}</p>}
    </div>}
    {selected === "operations_triage" && <div className="knowledge-skill-action">
      <p>Prepare an operations run. Any ticket creation requires a separate human decision.</p>
      <form className="knowledge-ingest-form" onSubmit={(event) => void prepareTriage(event)}>
        <label>Complaint or operational issue<textarea value={triageText} maxLength={2000} required onChange={(event) => setTriageText(event.target.value)} /></label>
        <label>Area (optional)<input value={area} maxLength={120} onChange={(event) => setArea(event.target.value)} /></label>
        <button type="submit" className="knowledge-btn-primary" disabled={busy || !triageText.trim()}>Prepare triage</button>
      </form>
      {run && <div className="knowledge-confirm-box" role="status"><strong>Run {run.run_id}</strong> · {run.status}
        {run.priority_score != null && <span> · priority {run.priority_score.toFixed(2)}</span>}
        {run.status === "pending_approval" && skills.some((skill) => skill.id === "operations_approve") && (
          confirmDecision ? (
            <div className="knowledge-confirm-actions" role="alertdialog" aria-label="Confirm operations decision">
              <span>
                {confirmDecision === "approve"
                  ? `Confirm approving run ${run.run_id} and creating an operational ticket?`
                  : `Confirm rejecting run ${run.run_id}?`}
              </span>
              <button type="button" className="knowledge-btn-primary" disabled={busy}
                onClick={() => { const d = confirmDecision; setConfirmDecision(null); void decide(d); }}>
                {busy ? "Submitting…" : `Confirm ${confirmDecision}`}
              </button>
              <button type="button" className="knowledge-btn-secondary" disabled={busy}
                onClick={() => setConfirmDecision(null)}>Cancel</button>
            </div>
          ) : (
            <div className="knowledge-confirm-actions">
              <button type="button" className="knowledge-btn-primary" disabled={busy} onClick={() => setConfirmDecision("approve")}>Approve and create ticket</button>
              <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => setConfirmDecision("reject")}>Reject run</button>
            </div>
          )
        )}
        {run.ticket_id && <p>Created ticket {run.ticket_id}</p>}
      </div>}
    </div>}
    {error && <p className="knowledge-refusal-reason" role="alert">{error}</p>}
  </section>;
}
