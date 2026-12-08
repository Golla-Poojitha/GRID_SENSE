import { useEffect, useState, type FormEvent } from "react";
import { apiGet, apiUpload, type ApiError } from "../../api/client";

type Run = { run_id: string; filename: string; status: string; rows_in: number; drift: number | null;
  candidate_version: string | null; champion_before: string | null; champion_after: string | null; error: string | null };
type Model = { name: string; champion: string | null; challenger: string | null; metric: number | null };

export default function PlatformDataAdmin() {
  const [file, setFile] = useState<File | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [model, setModel] = useState<Model | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function refresh() {
    const models = await apiGet<{ models: Model[] }>("/api/v1/platform/models");
    setModel(models.models.find((item) => item.name === "anomaly") ?? null);
    if (run) setRun(await apiGet<Run>(`/api/v1/platform/datasets/${encodeURIComponent(run.run_id)}`));
  }
  useEffect(() => {
    void refresh().catch((cause: ApiError) => setError(cause.message));
  // The run id is the only polling dependency.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run?.run_id]);
  useEffect(() => {
    if (!run || ["succeeded", "failed"].includes(run.status)) return;
    const timer = window.setInterval(() => void refresh().catch((cause: ApiError) => setError(cause.message)), 3000);
    return () => window.clearInterval(timer);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run?.run_id, run?.status]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setBusy(true); setError("");
    try {
      const result = await apiUpload<Run & { duplicate?: boolean }>("/api/v1/platform/datasets", file);
      setRun(result);
      setFile(null);
      await refresh();
    } catch (cause) { setError((cause as ApiError).message); }
    finally { setBusy(false); }
  }

  return <main className="platform-admin-page">
    <header><p className="ops-eyebrow">Platform administration</p><h1>Data &amp; model lifecycle</h1>
      <p>Upload a new meter-reading dataset to Bronze. It is trained as a challenger in Silver; a champion changes only when measured feature PSI is above 0.05.</p></header>
    <section className="ops-panel"><h2>Upload dataset</h2>
      <form className="ops-form" onSubmit={(event) => void submit(event)}>
        <label>Meter readings CSV or gzip CSV
          <input type="file" accept=".csv,.gz" required onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
        </label>
        <button className="ops-button ops-button-primary" disabled={!file || busy}>{busy ? "Uploading…" : "Upload and train challenger"}</button>
        <small>Filename must start with <code>meter_readings_raw_</code>. Max 50 MiB. Identical content is queued once.</small>
      </form>
      {error && <p role="alert">{error}</p>}
    </section>
    <section className="ops-panel"><h2>Active anomaly model</h2>
      <p>Champion: <strong>{model?.champion ?? "Not promoted yet"}</strong></p>
      <p>Latest challenger: <strong>{model?.challenger ?? "None"}</strong></p>
      <p>Latest measured drift: <strong>{model?.metric == null ? "Not available" : model.metric.toFixed(5)}</strong></p>
    </section>
    {run && <section className="ops-panel" aria-live="polite"><h2>Dataset run</h2>
      <dl><dt>File</dt><dd>{run.filename}</dd><dt>Run</dt><dd>{run.run_id}</dd><dt>Status</dt><dd>{run.status}</dd>
        <dt>Rows</dt><dd>{run.rows_in}</dd><dt>Maximum feature PSI</dt><dd>{run.drift == null ? "No comparable baseline" : run.drift.toFixed(5)}</dd>
        <dt>Candidate</dt><dd>{run.candidate_version ?? "Waiting"}</dd><dt>Champion after run</dt><dd>{run.champion_after ?? run.champion_before ?? "Unchanged"}</dd></dl>
      {run.error && <p role="alert">{run.error}</p>}
    </section>}
  </main>;
}
