import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAnomalies, useAnomalyDetail } from "./api";
import AnomalyTable from "./AnomalyTable";
import MeterDetail from "./MeterDetail";
import { formatTime } from "./format";
import { ApiState, EmptyState, LoadingState } from "./StateViews";
import "./anomalies.css";

const categories = ["All", "Household", "Commercial", "Industrial"] as const;
type CategoryFilter = typeof categories[number];

function normalizeCategory(category: string): string {
  const value = category.toLowerCase();
  if (["home", "household", "residential"].includes(value)) return "household";
  return value;
}

export default function AnomalyInbox() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [selectedMeter, setSelectedMeter] = useState<string | null>(null);
  const feederId = searchParams.get("feeder_id") ?? "";
  const topK = Number(searchParams.get("top_k") ?? 40);
  const activeCategory = (searchParams.get("category") ?? "All") as CategoryFilter;
  const query = useAnomalies({ feederId, topK: [20, 40, 100].includes(topK) ? topK : 40 });

  const filteredItems = useMemo(() => (query.data?.items ?? []).filter((item) =>
    activeCategory === "All" || normalizeCategory(item.category) === activeCategory.toLowerCase()),
  [query.data?.items, activeCategory]);
  const currentMeter = filteredItems.some((item) => item.meter_id === selectedMeter)
    ? selectedMeter
    : filteredItems[0]?.meter_id ?? null;
  const detailQuery = useAnomalyDetail(currentMeter);

  function updateFilter(key: string, value: string) {
    const next = new URLSearchParams(searchParams);
    if (value) next.set(key, value);
    else next.delete(key);
    setSearchParams(next, { replace: true });
  }

  return <main className="anomaly-page">
    <section className="page-heading">
      <div><span className="eyebrow">Inspection operations</span><h1>Anomaly Inbox</h1>
        <p>A high score means unusual, not proven theft.</p></div>
      <div className="provenance-chips">
        <span className="provenance-chip"><span className="chip-label">Data as of</span>{formatTime(typeof detailQuery.data?.features.as_of === "string" ? detailQuery.data.features.as_of : null)}</span>
        <span className="provenance-chip"><span className="chip-label">Scored at</span>{formatTime(query.data?.items[0]?.scored_at)}</span>
        <span className="provenance-chip"><span className="chip-label">Model</span>{query.data?.model_version ?? "—"}</span>
      </div>
    </section>

    {query.isError && <ApiState error={query.error} onRetry={() => void query.refetch()} />}
    {query.isPending && <LoadingState label="Loading ranked meters…" />}
    {query.isSuccess && <>
      <section className="summary-grid" aria-label="Inspection summary">
        <article className="summary-card"><span>Inspection capacity</span><strong>{topK}</strong><small>meters in this view</small></article>
        <article className="summary-card"><span>Flagged for inspection</span><strong>{filteredItems.filter((item) => item.flagged).length}</strong><small>within current filters</small></article>
        <article className="summary-card"><span>High score</span><strong>{filteredItems.filter((item) => item.score >= 0.8).length}</strong><small>score ≥ 0.80</small></article>
      </section>

      <section className="filter-bar" aria-label="Anomaly filters">
        <label>Feeder
          <select value={feederId} onChange={(event) => updateFilter("feeder_id", event.target.value)}>
            <option value="">All feeders</option>
            {Array.from({ length: 12 }, (_, index) => `F${String(index + 1).padStart(2, "0")}`).map((id) => <option key={id} value={id}>{id}</option>)}
          </select>
        </label>
        <fieldset className="category-filter"><legend>Category</legend>
          {categories.map((category) => <button key={category} type="button" className={activeCategory === category ? "active-filter" : ""}
            aria-pressed={activeCategory === category} onClick={() => updateFilter("category", category === "All" ? "" : category)}>{category}</button>)}
        </fieldset>
        <label>Show top
          <select value={topK} onChange={(event) => updateFilter("top_k", event.target.value === "40" ? "" : event.target.value)}>
            <option value={20}>20</option><option value={40}>40</option><option value={100}>100</option>
          </select>
        </label>
        <span className="result-count">{filteredItems.length} meters</span>
      </section>

      <div className="inbox-layout">
        <section className="table-panel" aria-label="Ranked anomaly meters">
          {filteredItems.length === 0 ? <EmptyState /> : <AnomalyTable items={filteredItems} selectedId={currentMeter} onSelect={setSelectedMeter} />}
        </section>
        <MeterDetail meterId={currentMeter} />
      </div>
    </>}
  </main>;
}
