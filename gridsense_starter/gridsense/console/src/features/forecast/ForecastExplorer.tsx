import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import AccuracyPanel from "./AccuracyPanel";
import { useFeederAccuracy, useFeederForecast, useForecastSummary } from "./api";
import FeederSummaryTable from "./FeederSummaryTable";
import ForecastChart from "./ForecastChart";
import { formatIstDateTime, formatKw, formatKwh, formatPct, formatWapePct } from "./format";
import { ApiState, EmptyState, LoadingState } from "./StateViews";
import "./forecast.css";

const ALL_FEEDERS = Array.from({ length: 12 }, (_, idx) => `F${String(idx + 1).padStart(2, "0")}`);
const HORIZONS = [24, 48, 72, 168] as const;
const WINDOWS = ["7d", "14d", "30d", "90d", "all"] as const;

export default function ForecastExplorer() {
  const [searchParams, setSearchParams] = useSearchParams();
  const feederParam = searchParams.get("feeder")?.toUpperCase() || "F01";
  const selectedFeeder = /^F\d{2}$/.test(feederParam) ? feederParam : "F01";

  const horizonParam = Number(searchParams.get("horizon") ?? 24);
  const horizon = HORIZONS.includes(horizonParam as (typeof HORIZONS)[number]) ? horizonParam : 24;

  const windowParam = searchParams.get("window") ?? "30d";
  const windowStr = WINDOWS.includes(windowParam as (typeof WINDOWS)[number]) ? windowParam : "30d";

  const summaryQuery = useForecastSummary();
  const forecastQuery = useFeederForecast(selectedFeeder, horizon, windowStr);
  const accuracyQuery = useFeederAccuracy(selectedFeeder, windowStr);

  const selectedSummary = useMemo(
    () => summaryQuery.data?.items.find((item) => item.feeder_id === selectedFeeder) ?? null,
    [summaryQuery.data?.items, selectedFeeder],
  );

  function updateParam(key: string, value: string) {
    const next = new URLSearchParams(searchParams);
    next.set(key, value);
    setSearchParams(next, { replace: true });
  }

  const activeModelVersion =
    forecastQuery.data?.model_version ?? summaryQuery.data?.model_version ?? "—";
  const activeAsOf = forecastQuery.data?.as_of ?? summaryQuery.data?.as_of ?? null;
  const isStale = Boolean(forecastQuery.data?.is_stale ?? summaryQuery.data?.is_stale);
  const authBlocked = Boolean(summaryQuery.isError && [401, 403].includes(summaryQuery.error.status));

  return (
    <main className="forecast-page">
      <section className="forecast-heading">
        <div>
          <span className="forecast-eyebrow">Demand planning &amp; reserve margin</span>
          <h1>Forecast Explorer</h1>
          <p>Hourly feeder load predictions benchmarked against naive and Ridge baselines.</p>
        </div>

        <div className="forecast-provenance-chips">
          {isStale && (
            <span className="forecast-stale-chip" role="status">
              Stale relative to data as-of
            </span>
          )}
          <span className="forecast-provenance-chip">
            <span className="chip-label">Data as of</span>
            {activeAsOf ? `${formatIstDateTime(activeAsOf)} IST` : "—"}
          </span>
          <span className="forecast-provenance-chip">
            <span className="chip-label">Model</span>
            {activeModelVersion}
          </span>
        </div>
      </section>

      <section className="forecast-filter-bar" aria-label="Forecast controls">
        <label>
          Feeder
          <select
            aria-label="Feeder"
            value={selectedFeeder}
            onChange={(e) => updateParam("feeder", e.target.value)}
          >
            {ALL_FEEDERS.map((fid) => (
              <option key={fid} value={fid}>
                {fid}
              </option>
            ))}
          </select>
        </label>

        <label>
          Horizon
          <select
            aria-label="Horizon"
            value={horizon}
            onChange={(e) => updateParam("horizon", e.target.value)}
          >
            {HORIZONS.map((h) => (
              <option key={h} value={h}>
                Next {h}h
              </option>
            ))}
          </select>
        </label>

        <label>
          Accuracy window
          <select
            aria-label="Accuracy window"
            value={windowStr}
            onChange={(e) => updateParam("window", e.target.value)}
          >
            {WINDOWS.map((w) => (
              <option key={w} value={w}>
                {w === "all" ? "All history" : `Last ${w}`}
              </option>
            ))}
          </select>
        </label>
      </section>

      {summaryQuery.isError && (
        <ApiState error={summaryQuery.error} onRetry={() => void summaryQuery.refetch()} />
      )}

      <section className="forecast-summary-grid" aria-label="Selected feeder forecast KPIs">
        <article className="forecast-summary-card">
          <span>Tomorrow&apos;s peak ({selectedFeeder})</span>
          <strong>{formatKw(selectedSummary?.peak_kw)}</strong>
          <small>
            {selectedSummary?.peak_ts ? `${formatIstDateTime(selectedSummary.peak_ts)} IST` : "—"}
          </small>
        </article>
        <article className="forecast-summary-card">
          <span>Next 24h energy</span>
          <strong>{formatKwh(selectedSummary?.energy_kwh)}</strong>
          <small>Integrated hourly kW</small>
        </article>
        <article className="forecast-summary-card">
          <span>Rated capacity utilization</span>
          <strong>{formatPct(selectedSummary?.peak_utilization_pct)}</strong>
          <small>
            {selectedSummary?.rated_kw != null ? `Rated ${formatKw(selectedSummary.rated_kw)}` : "Rated load"}
          </small>
        </article>
        <article className="forecast-summary-card">
          <span>WAPE ({windowStr})</span>
          <strong>{formatWapePct(accuracyQuery.data?.wape)}</strong>
          <small>Active model: {activeModelVersion}</small>
        </article>
      </section>

      {!authBlocked && (
        <div className="forecast-layout">
          <div className="forecast-main-col">
            {forecastQuery.isPending && <LoadingState label={`Loading ${selectedFeeder} forecast…`} />}
            {forecastQuery.isError && (
              <ApiState error={forecastQuery.error} onRetry={() => void forecastQuery.refetch()} />
            )}
            {forecastQuery.isSuccess && forecastQuery.data.points.length === 0 && (
              <EmptyState>No hourly forecast points available for this feeder.</EmptyState>
            )}
            {forecastQuery.isSuccess && forecastQuery.data.points.length > 0 && (
              <ForecastChart
                feederId={forecastQuery.data.feeder_id}
                points={forecastQuery.data.points}
                actuals={forecastQuery.data.actuals}
                ratedKw={selectedSummary?.rated_kw}
              />
            )}

            <AccuracyPanel
              accuracy={accuracyQuery.data}
              isPending={accuracyQuery.isPending}
              isError={accuracyQuery.isError}
              error={accuracyQuery.error}
              onRetry={() => void accuracyQuery.refetch()}
            />
          </div>

          <div className="forecast-side-col">
            {summaryQuery.isPending && <LoadingState label="Loading 12-feeder summary…" />}
            {summaryQuery.isSuccess && (
              <FeederSummaryTable
                items={summaryQuery.data.items}
                selectedFeeder={selectedFeeder}
                onSelect={(fid) => updateParam("feeder", fid)}
              />
            )}
          </div>
        </div>
      )}
    </main>
  );
}
