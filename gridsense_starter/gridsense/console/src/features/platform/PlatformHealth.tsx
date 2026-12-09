import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../../api/client";
import { formatLabel, formatStatus } from "../../shared/format";
import { formatIstDateTime } from "../forecast/format";
import {
  usePipelineStatus,
  usePlatformDrift,
  usePlatformModels,
  usePlatformReadiness,
  type PipelineRun,
} from "./api";
import "./platform.css";

function errorDescription(error: ApiError): string {
  if (error.status === 401) return "Please sign in to inspect platform telemetry.";
  if (error.status === 403) return "Your role cannot view admin platform telemetry (admin role required).";
  if (error.status === 0 || error.status === 502 || error.status === 503 || error.status === 504) {
    return "Platform service is unreachable or degraded. Try again shortly.";
  }
  return error.message || "Could not load platform data.";
}

function SectionError({ label, error }: { label: string; error: ApiError }) {
  return (
    <div className="platform-state platform-state-error" role="alert">
      <strong>{label} unavailable</strong>
      <p>{errorDescription(error)}</p>
      {error.requestId && <small>Request ID: <code>{error.requestId}</code></small>}
    </div>
  );
}

function quarantineRate(run: PipelineRun): string {
  if (run.rows_in <= 0) return "0.00%";
  return `${((run.rows_quarantined / run.rows_in) * 100).toFixed(2)}%`;
}

function driftBadgeClass(status: string): string {
  const normalized = status.toLowerCase();
  if (normalized.includes("major") || normalized.includes("alert") || normalized.includes("critical")) {
    return "platform-badge platform-badge-danger";
  }
  if (normalized.includes("moderate") || normalized.includes("warn")) {
    return "platform-badge platform-badge-warn";
  }
  return "platform-badge platform-badge-ok";
}

export default function PlatformHealth() {
  const queryClient = useQueryClient();
  const readiness = usePlatformReadiness();
  const pipeline = usePipelineStatus();
  const models = usePlatformModels();
  const drift = usePlatformDrift();
  const [refreshing, setRefreshing] = useState(false);
  const [lastRefreshedAt, setLastRefreshedAt] = useState<string | null>(null);

  const isRefreshing = refreshing || readiness.isFetching || pipeline.isFetching || models.isFetching || drift.isFetching;
  const latestDataTs = Math.max(
    readiness.dataUpdatedAt,
    pipeline.dataUpdatedAt,
    models.dataUpdatedAt,
    drift.dataUpdatedAt,
  );
  const lastUpdatedIso = lastRefreshedAt ?? (latestDataTs > 0 ? new Date(latestDataTs).toISOString() : null);

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await queryClient.invalidateQueries({ queryKey: ["platform"] });
      await Promise.all([
        readiness.refetch({ cancelRefetch: true }),
        pipeline.refetch({ cancelRefetch: true }),
        models.refetch({ cancelRefetch: true }),
        drift.refetch({ cancelRefetch: true }),
      ]);
      setLastRefreshedAt(new Date().toISOString());
    } finally {
      setRefreshing(false);
    }
  }

  const degradedSections: string[] = [];
  if (readiness.isError) degradedSections.push("Platform readiness");
  if (pipeline.isError && pipeline.error.status !== 401 && pipeline.error.status !== 403) {
    degradedSections.push("Pipeline status");
  }
  if (models.isError && models.error.status !== 401 && models.error.status !== 403) {
    degradedSections.push("Model registry");
  }
  if (drift.isError && drift.error.status !== 401 && drift.error.status !== 403) {
    degradedSections.push("Drift monitor");
  }

  const runs = pipeline.data?.runs ?? [];
  const totalIn = runs.reduce((acc, run) => acc + run.rows_in, 0);
  const totalQuarantined = runs.reduce((acc, run) => acc + run.rows_quarantined, 0);
  const overallQualityPct = totalIn > 0
    ? `${(((totalIn - totalQuarantined) / totalIn) * 100).toFixed(2)}%`
    : "—";

  const isHealthy = readiness.isSuccess && degradedSections.length === 0;

  return (
    <main className="platform-health">
      <section className="operations-heading">
        <div>
          <span className="operations-eyebrow">MLOps &amp; data reliability</span>
          <h1>Platform Health</h1>
          <p>Pipeline runs, quarantine rates, registered model versions, drift indicators, and service readiness.</p>
        </div>
        <div className="platform-status-pill" role="status">
          <span>System status</span>
          <strong className={readiness.isPending ? "" : isHealthy ? "status-ok" : "status-degraded"}>
            {readiness.isPending ? "Checking…" : isHealthy ? "Operational" : "Degraded"}
          </strong>
          <small>
            {readiness.data?.database
              ? `Database: ${readiness.data.database}`
              : readiness.isError
                ? "Readiness probe failed"
                : "Checking dependencies"}
          </small>
        </div>
      </section>

      {degradedSections.length > 0 && (
        <div className="platform-degraded-banner" role="alert">
          <strong>Degraded mode:</strong> Unable to reach {degradedSections.join(", ")}. Available panels remain usable.
        </div>
      )}

      <section className="platform-summary-grid" aria-label="Platform key indicators">
        <article className="platform-kpi">
          <span>Pipeline stages recorded</span>
          <strong>{pipeline.isPending ? "…" : pipeline.isError ? "—" : runs.length}</strong>
          <small>Latest Medallion &amp; ingestion runs</small>
        </article>
        <article className="platform-kpi">
          <span>Accepted data rate</span>
          <strong>{pipeline.isPending ? "…" : pipeline.isError ? "—" : overallQualityPct}</strong>
          <small>{pipeline.data ? `${totalQuarantined.toLocaleString()} rows quarantined` : "Quarantine ratio across runs"}</small>
        </article>
        <article className="platform-kpi">
          <span>Registered models</span>
          <strong>{models.isPending ? "…" : models.isError ? "—" : models.data.models.length}</strong>
          <small>Champion &amp; challenger aliases</small>
        </article>
        <article className="platform-kpi">
          <span>Drift signals</span>
          <strong>{drift.isPending ? "…" : drift.isError ? "—" : drift.data.items.length}</strong>
          <small>PSI / KS input &amp; feature checks</small>
        </article>
      </section>

      <section className="platform-section" aria-labelledby="pipeline-runs-heading">
        <div className="platform-section-header">
          <h2 id="pipeline-runs-heading">Pipeline runs &amp; data quality</h2>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            {lastUpdatedIso && <small role="status">Updated {formatIstDateTime(lastUpdatedIso)}</small>}
            <button
              type="button"
              className="quiet-button"
              disabled={isRefreshing}
              onClick={() => void handleRefresh()}
            >
              {isRefreshing ? "Refreshing…" : "Refresh"}
            </button>
          </div>
        </div>
        {pipeline.isPending ? (
          <p className="platform-state" role="status">Loading pipeline runs…</p>
        ) : pipeline.isError ? (
          <SectionError label="Pipeline status" error={pipeline.error} />
        ) : runs.length === 0 ? (
          <p className="platform-state">No pipeline runs recorded yet. Run the ingestion pipeline to populate shared tables.</p>
        ) : (
          <div className="platform-table-wrap">
            <table className="platform-table">
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Status</th>
                  <th>Started (IST)</th>
                  <th>Rows in</th>
                  <th>Quarantined</th>
                  <th>Quarantine rate</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => (
                  <tr key={run.run_id}>
                    <td><code>{run.run_id}</code></td>
                    <td>
                      <span className={run.status === "succeeded" ? "platform-badge platform-badge-ok" : "platform-badge platform-badge-warn"}>
                        {formatStatus(run.status)}
                      </span>
                    </td>
                    <td>{formatIstDateTime(run.started)}</td>
                    <td>{run.rows_in.toLocaleString()}</td>
                    <td>{run.rows_quarantined.toLocaleString()}</td>
                    <td>{quarantineRate(run)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="platform-two-col">
        <section className="platform-section" aria-labelledby="models-heading">
          <h2 id="models-heading">Model versions</h2>
          {models.isPending ? (
            <p className="platform-state" role="status">Loading model registry…</p>
          ) : models.isError ? (
            <SectionError label="Model registry" error={models.error} />
          ) : models.data.models.length === 0 ? (
            <p className="platform-state">No champion or challenger models registered yet.</p>
          ) : (
            <div className="platform-table-wrap">
              <table className="platform-table">
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>Champion</th>
                    <th>Challenger</th>
                    <th>Metric (PSI / WAPE)</th>
                  </tr>
                </thead>
                <tbody>
                  {models.data.models.map((item) => (
                    <tr key={item.name}>
                      <td><strong>{formatLabel(item.name)}</strong></td>
                      <td><code>{item.champion ?? "—"}</code></td>
                      <td><code>{item.challenger ?? "—"}</code></td>
                      <td>{item.metric !== null ? item.metric.toFixed(4) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="platform-section" aria-labelledby="drift-heading">
          <h2 id="drift-heading">Drift indicators (PSI)</h2>
          {drift.isPending ? (
            <p className="platform-state" role="status">Loading drift metrics…</p>
          ) : drift.isError ? (
            <SectionError label="Drift monitor" error={drift.error} />
          ) : drift.data.items.length === 0 ? (
            <p className="platform-state">
              No drift measurements reported yet. PSI values appear once reference and current windows are scored.
            </p>
          ) : (
            <div className="platform-table-wrap">
              <table className="platform-table">
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>Feature</th>
                    <th>PSI</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {drift.data.items.map((item) => (
                    <tr key={`${item.model}-${item.feature}`}>
                      <td>{formatLabel(item.model)}</td>
                      <td><code>{item.feature}</code></td>
                      <td>{item.psi.toFixed(4)}</td>
                      <td><span className={driftBadgeClass(item.status)}>{formatStatus(item.status)}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
