import { formatIstHourTick, formatKw, formatKwh, formatPct } from "./format";
import { EmptyState } from "./StateViews";
import type { ForecastSummaryItem } from "./types";

type Props = {
  items: ForecastSummaryItem[];
  selectedFeeder: string;
  onSelect: (feederId: string) => void;
};

export default function FeederSummaryTable({ items, selectedFeeder, onSelect }: Props) {
  if (items.length === 0) {
    return (
      <aside className="forecast-card">
        <EmptyState>No feeder summaries available yet.</EmptyState>
      </aside>
    );
  }

  return (
    <aside className="forecast-card" aria-label="Next-day feeder summary">
      <div className="forecast-card-head">
        <div>
          <span className="forecast-eyebrow">All 12 feeders · Next 24h</span>
          <h2>Feeder Peak &amp; Energy</h2>
        </div>
      </div>

      <div className="forecast-table-scroll">
        <table className="forecast-table">
          <thead>
            <tr>
              <th scope="col">Feeder</th>
              <th scope="col">Peak (kW)</th>
              <th scope="col">Peak time (IST)</th>
              <th scope="col">Energy (kWh)</th>
              <th scope="col">Util %</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const selected = item.feeder_id === selectedFeeder;
              const highLoad = (item.peak_utilization_pct ?? 0) >= 85;
              return (
                <tr
                  key={item.feeder_id}
                  className={selected ? "forecast-selected-row" : undefined}
                  onClick={() => onSelect(item.feeder_id)}
                  style={{ cursor: "pointer" }}
                >
                  <td>
                    <button
                      type="button"
                      className="forecast-feeder-btn"
                      aria-label={`Select feeder ${item.feeder_id}`}
                      aria-pressed={selected}
                      onClick={(event) => {
                        event.stopPropagation();
                        onSelect(item.feeder_id);
                      }}
                    >
                      {item.feeder_id}
                    </button>
                  </td>
                  <td className="num">{formatKw(item.peak_kw)}</td>
                  <td>{formatIstHourTick(item.peak_ts)}</td>
                  <td className="num">{formatKwh(item.energy_kwh)}</td>
                  <td className="num">
                    <span className={highLoad ? "forecast-warn-badge" : "forecast-ok-badge"}>
                      {formatPct(item.peak_utilization_pct)}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </aside>
  );
}
