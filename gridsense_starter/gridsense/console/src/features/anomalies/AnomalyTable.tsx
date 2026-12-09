import type { Anomaly } from "./types";
import { formatLabel } from "../../shared/format";
import { formatScore } from "./format";
import ReasonChips from "./ReasonChips";

type AnomalyTableProps = { items: Anomaly[]; selectedId: string | null; onSelect: (meterId: string) => void };

export default function AnomalyTable({ items, selectedId, onSelect }: AnomalyTableProps) {
  return <div className="table-scroll">
    <table className="anomaly-table">
      <thead><tr><th scope="col">Rank</th><th scope="col">Meter</th><th scope="col">Feeder</th>
        <th scope="col">Category</th><th scope="col">Score</th><th scope="col">Reasons</th><th scope="col">Queue</th></tr></thead>
      <tbody>
        {items.map((item) => <tr key={item.meter_id} className={selectedId === item.meter_id ? "selected-row" : undefined}
          onClick={() => onSelect(item.meter_id)} style={{ cursor: "pointer" }}>
          <td className="rank-cell">{item.rank}</td>
          <td><button className="meter-link" type="button" onClick={(event) => { event.stopPropagation(); onSelect(item.meter_id); }} aria-label={`View details for ${item.meter_id}`}>{item.meter_id}</button></td>
          <td>{item.feeder_id}</td><td><span className="category-tag">{formatLabel(item.category)}</span></td>
          <td><div className="score-cell"><strong>{formatScore(item.score)}</strong><span className="score-track" aria-label={`Score ${formatScore(item.score)}`}><span style={{ width: `${Math.max(0, Math.min(1, item.score)) * 100}%` }} /></span></div></td>
          <td><ReasonChips reasons={item.reasons} /></td>
          <td>{item.flagged ? <span className="flag-badge">Flagged</span> : <span className="muted">—</span>}</td>
        </tr>)}
      </tbody>
    </table>
  </div>;
}
