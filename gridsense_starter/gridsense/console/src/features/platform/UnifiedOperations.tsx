import { Link } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { formatIstDateTime } from "../../shared/format";
import { useAnomalies } from "../anomalies/api";
import { useFeederForecast, useForecastSummary } from "../forecast/api";
import ForecastChart from "../forecast/ForecastChart";
import { formatKw, formatKwh } from "../forecast/format";
import type { ForecastSummaryItem } from "../forecast/types";
import { useRuns } from "../operations/api";
import { usePlatformReadiness } from "./api";
import "../forecast/forecast.css";
import "./platform.css";

function serviceErrorText(error: ApiError | null | undefined, label: string, roleHint?: string): string {
  if (error?.status === 401) return `Sign in to view ${label}`;
  if (error?.status === 403) return roleHint ?? `Your role cannot view ${label}`;
  return `${label.charAt(0).toUpperCase() + label.slice(1)} unavailable`;
}

export default function UnifiedOperations() {
  const forecast = useForecastSummary();
  const anomalies = useAnomalies({ feederId: "", topK: 40 });
  const pendingRuns = useRuns("pending_approval");
  const readiness = usePlatformReadiness();

  const peak = forecast.data?.items.reduce<ForecastSummaryItem | undefined>((current, item) =>
    !current || item.peak_kw > current.peak_kw ? item : current, undefined);
  const focusFeeder = peak?.feeder_id ?? "F01";
  const timeline = useFeederForecast(focusFeeder, 24);
  const focusRatedKw = forecast.data?.items.find((item) => item.feeder_id === focusFeeder)?.rated_kw;
  const flagged = anomalies.data?.items.filter((item) => item.flagged).length ?? 0;
  const anomalyError = anomalies.error as ApiError | null;
  const pendingCount = pendingRuns.data?.items?.length ?? 0;

  const unavailableServices: string[] = [];
  if (readiness.isError) unavailableServices.push("Platform");
  if (forecast.isError && forecast.error.status !== 401 && forecast.error.status !== 403) {
    unavailableServices.push("Forecast");
  }
  if (anomalies.isError && anomalyError?.status !== 401 && anomalyError?.status !== 403) {
    unavailableServices.push("Anomaly");
  }
  if (pendingRuns.isError && pendingRuns.error.status !== 401 && pendingRuns.error.status !== 403) {
    unavailableServices.push("Operations Agent");
  }
  const healthChecking = readiness.isPending && forecast.isPending && anomalies.isPending;
  const systemHealthy = unavailableServices.length === 0 && !healthChecking;

  return <main className="operations-overview">
    <section className="operations-heading">
      <div>
        <span className="operations-eyebrow">GridSense control room</span>
        <h1>Operations overview</h1>
        <p>Forecast planning, inspection priorities, and approval queue in one workspace.</p>
      </div>
      <div className="operations-asof">
        <span>Forecast data as of</span>
        <strong>{formatIstDateTime(forecast.data?.as_of)}</strong>
        <small>{forecast.data?.is_stale ? "Forecast is stale" : "Current for the loaded data window"}</small>
      </div>
    </section>

    <section className="operations-metrics" aria-label="Control room summary">
      <article className="operations-card operations-card-forecast">
        <span>Highest next 24h feeder peak</span>
        <strong>{forecast.isPending ? "Loading…" : formatKw(peak?.peak_kw)}</strong>
        <small>{peak ? `${peak.feeder_id} · ${formatIstDateTime(peak.peak_ts)}` : "No forecast summary available"}</small>
        {forecast.isError && <small className="operations-error" role="alert">
          {serviceErrorText(forecast.error, "forecast summary")}
        </small>}
        <Link to="/forecast">Open Forecast Explorer <span aria-hidden="true">→</span></Link>
      </article>

      <article className="operations-card operations-card-anomaly">
        <span>Flagged inspection candidates</span>
        <strong>{anomalies.isPending ? "Loading…" : anomalies.isError ? "—" : flagged}</strong>
        <small>{anomalies.data ? `${anomalies.data.items.length} meters ranked · ${anomalies.data.model_version}` : "Top 40 inspection list"}</small>
        {anomalies.isError && <small className="operations-error" role="alert">
          {serviceErrorText(anomalyError, "anomaly inbox")}
        </small>}
        <Link to="/anomalies">Open Anomaly Inbox <span aria-hidden="true">→</span></Link>
      </article>

      <article className="operations-card operations-card-operations">
        <span>Runs awaiting approval</span>
        <strong>{pendingRuns.isPending ? "Loading…" : pendingRuns.isError ? "—" : pendingCount}</strong>
        <small>{pendingRuns.isSuccess ? "Operator sign-off required before dispatch" : "Triage approval queue"}</small>
        {pendingRuns.isError && <small className="operations-error" role="alert">
          {serviceErrorText(pendingRuns.error, "approval queue", "Operator role required")}
        </small>}
        <Link to="/operations">Open Operations Console <span aria-hidden="true">→</span></Link>
      </article>

      <article className="operations-card operations-card-health">
        <span>System health</span>
        <strong className={healthChecking ? "" : systemHealthy ? "status-ok" : "status-degraded"}>
          {healthChecking ? "Checking…" : systemHealthy ? "Healthy" : "Degraded"}
        </strong>
        <small>
          {healthChecking
            ? "Probing GridSense services"
            : systemHealthy
              ? "All connected services responding"
              : `Unavailable: ${unavailableServices.join(", ")}`}
        </small>
        <Link to="/platform">Open Platform Health <span aria-hidden="true">→</span></Link>
      </article>
    </section>

    <section className="operations-timeseries" aria-label="Forecast time series">
      {timeline.isPending ? <p className="operations-empty" role="status">Loading {focusFeeder} time series…</p>
        : timeline.isError ? <p className="operations-empty" role="alert">
          {timeline.error.status === 401
            ? "Sign in to view the feeder demand time series."
            : timeline.error.status === 403
              ? "Your role cannot view feeder demand forecasts."
              : "Forecast time series unavailable. The Anomaly Inbox remains available independently."}
        </p>
          : timeline.data && <ForecastChart feederId={focusFeeder} points={timeline.data.points} ratedKw={focusRatedKw} />}
    </section>

    <section className="operations-feeders" aria-labelledby="feeder-heading">
      <div className="operations-section-heading">
        <div><span className="operations-eyebrow">Feeder planning</span><h2 id="feeder-heading">Next 24 hours</h2></div>
        <Link to="/forecast">View all forecast controls</Link>
      </div>
      {forecast.isError ? <p className="operations-empty" role="status">
        {forecast.error.status === 401
          ? "Sign in to view next-24h feeder forecasts."
          : forecast.error.status === 403
            ? "Your role cannot view feeder forecast summaries."
            : "Forecast summaries are unavailable. The Anomaly Inbox remains available independently."}
      </p>
        : forecast.isPending ? <p className="operations-empty" role="status">Loading feeder forecasts…</p>
          : forecast.data?.items.length ? <div className="operations-feeder-grid">
            {forecast.data.items.slice().sort((a, b) => b.peak_kw - a.peak_kw).slice(0, 6).map((item) => (
              <Link className="operations-feeder" key={item.feeder_id} to={`/forecast?feeder=${encodeURIComponent(item.feeder_id)}`} style={{ textDecoration: "none", color: "inherit" }}>
                <span>{item.feeder_id}</span><strong>{formatKw(item.peak_kw)}</strong><small>{formatKwh(item.energy_kwh)} forecast energy</small>
              </Link>
            ))}
          </div> : <p className="operations-empty">No feeder forecast rows are available.</p>}
    </section>
  </main>;
}
