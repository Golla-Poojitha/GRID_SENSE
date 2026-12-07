import { Link } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { useAnomalies } from "../anomalies/api";
import { useFeederForecast, useForecastSummary } from "../forecast/api";
import ForecastChart from "../forecast/ForecastChart";
import { formatIstDateTime, formatKw, formatKwh } from "../forecast/format";
import type { ForecastSummaryItem } from "../forecast/types";
import "../forecast/forecast.css";
import "./platform.css";

export default function UnifiedOperations() {
  const forecast = useForecastSummary();
  const anomalies = useAnomalies({ feederId: "", topK: 40 });
  const peak = forecast.data?.items.reduce<ForecastSummaryItem | undefined>((current, item) =>
    !current || item.peak_kw > current.peak_kw ? item : current, undefined);
  const focusFeeder = peak?.feeder_id ?? "F01";
  const timeline = useFeederForecast(focusFeeder, 24);
  const focusRatedKw = forecast.data?.items.find((item) => item.feeder_id === focusFeeder)?.rated_kw;
  const flagged = anomalies.data?.items.filter((item) => item.flagged).length ?? 0;
  const anomalyError = anomalies.error as ApiError | null;

  return <main className="operations-overview">
    <section className="operations-heading">
      <div>
        <span className="operations-eyebrow">GridSense control room</span>
        <h1>Operations overview</h1>
        <p>Forecast planning and inspection priorities in one workspace.</p>
      </div>
      <div className="operations-asof">
        <span>Forecast data as of</span>
        <strong>{formatIstDateTime(forecast.data?.as_of)} IST</strong>
        <small>{forecast.data?.is_stale ? "Forecast is stale" : "Current for the loaded data window"}</small>
      </div>
    </section>

    <section className="operations-metrics" aria-label="Forecast and anomaly summary">
      <article className="operations-card operations-card-forecast">
        <span>Highest next 24h feeder peak</span>
        <strong>{forecast.isPending ? "Loading…" : formatKw(peak?.peak_kw)}</strong>
        <small>{peak ? `${peak.feeder_id} · ${formatIstDateTime(peak.peak_ts)} IST` : "No forecast summary available"}</small>
        {forecast.isError && <small className="operations-error" role="alert">Forecast service unavailable</small>}
        <Link to="/forecast">Open Forecast Explorer <span aria-hidden="true">→</span></Link>
      </article>

      <article className="operations-card operations-card-anomaly">
        <span>Flagged inspection candidates</span>
        <strong>{anomalies.isPending ? "Loading…" : anomalies.isError ? "—" : flagged}</strong>
        <small>{anomalies.data ? `${anomalies.data.items.length} meters ranked · ${anomalies.data.model_version}` : "Top 40 inspection list"}</small>
        {anomalies.isError && <small className="operations-error" role="alert">
          {anomalyError?.message ?? "Anomaly service unavailable"}
        </small>}
        <Link to="/anomalies">Open Anomaly Inbox <span aria-hidden="true">→</span></Link>
      </article>
    </section>

    <section className="operations-timeseries" aria-label="Forecast time series">
      {timeline.isPending ? <p className="operations-empty" role="status">Loading {focusFeeder} time series…</p>
        : timeline.isError ? <p className="operations-empty" role="alert">Forecast time series unavailable. The Anomaly Inbox remains available independently.</p>
          : timeline.data && <ForecastChart feederId={focusFeeder} points={timeline.data.points} ratedKw={focusRatedKw} />}
    </section>

    <section className="operations-feeders" aria-labelledby="feeder-heading">
      <div className="operations-section-heading">
        <div><span className="operations-eyebrow">Feeder planning</span><h2 id="feeder-heading">Next 24 hours</h2></div>
        <Link to="/forecast">View all forecast controls</Link>
      </div>
      {forecast.isError ? <p className="operations-empty" role="status">Forecast summaries are unavailable. The Anomaly Inbox remains available independently.</p>
        : forecast.isPending ? <p className="operations-empty" role="status">Loading feeder forecasts…</p>
          : forecast.data?.items.length ? <div className="operations-feeder-grid">
            {forecast.data.items.slice().sort((a, b) => b.peak_kw - a.peak_kw).slice(0, 6).map((item) => <article className="operations-feeder" key={item.feeder_id}>
              <span>{item.feeder_id}</span><strong>{formatKw(item.peak_kw)}</strong><small>{formatKwh(item.energy_kwh)} forecast energy</small>
            </article>)}
          </div> : <p className="operations-empty">No feeder forecast rows are available.</p>}
    </section>
  </main>;
}
