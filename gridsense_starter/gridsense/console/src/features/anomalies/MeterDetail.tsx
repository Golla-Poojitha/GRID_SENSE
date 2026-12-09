import { Area, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatLabel } from "../../shared/format";
import { useAnomalyDetail } from "./api";
import { formatDate, formatFeature, formatKwh, formatScore, formatTime } from "./format";
import FeedbackButtons from "./FeedbackButtons";
import ReasonChips from "./ReasonChips";
import { ApiState, EmptyState, LoadingState } from "./StateViews";

export default function MeterDetail({ meterId }: { meterId: string | null }) {
  const query = useAnomalyDetail(meterId);
  if (!meterId) return <aside className="detail-panel"><EmptyState>Select a meter to see its details</EmptyState></aside>;
  if (query.isPending) return <aside className="detail-panel"><LoadingState label="Loading meter details…" /></aside>;
  if (query.isError) return <aside className="detail-panel"><ApiState error={query.error} onRetry={() => void query.refetch()} /></aside>;
  const detail = query.data;
  const chartData = detail.history_ts.map((day, index) => {
    const low = detail.peer_band_low_kwh[index];
    const high = detail.peer_band_high_kwh[index];
    return {
      day,
      meter: detail.history_kwh[index],
      peer: detail.peer_band_kwh[index],
      bandBase: low,
      bandRange: low == null || high == null ? null : Math.max(0, high - low),
    };
  });
  const dataAsOf = typeof detail.features.as_of === "string" ? detail.features.as_of : null;

  return <aside className="detail-panel" aria-label={`Details for ${detail.meter_id}`}>
    <div className="detail-heading">
      <div><span className="eyebrow">Meter profile</span><h2>{detail.meter_id}</h2></div>
      <span className="detail-score">{formatScore(detail.score)} <small>score</small></span>
    </div>
    <div className="detail-meta">
      <span>{detail.feeder_id}</span><span>{formatLabel(detail.category)}</span><span>Rank #{detail.rank}</span>
      <span>{detail.model_version}</span>
    </div>
    <div className="detail-asof"><span>Data as of {formatTime(dataAsOf)}</span></div>

    <section className="detail-section" aria-labelledby="history-heading">
      <div className="section-title"><div><span className="eyebrow">28 day view</span><h3 id="history-heading">Daily energy vs peers</h3></div>
        <span className="unit-label">kWh per day</span></div>
      <div className="chart-wrap">
        <ResponsiveContainer width="100%" height={260}>
          <ComposedChart data={chartData} margin={{ top: 8, right: 10, bottom: 8, left: 0 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.07)" vertical={false} />
            <XAxis dataKey="day" tickFormatter={formatDate} tick={{ fill: "#8E98B3", fontSize: 11 }} minTickGap={24} />
            <YAxis label={{ value: "kWh per day", angle: -90, position: "insideLeft", fill: "#8E98B3", fontSize: 11 }} tick={{ fill: "#8E98B3", fontSize: 11 }} />
            <Tooltip labelFormatter={(label) => formatDate(String(label))}
              formatter={(value, name, item) => {
                if (item.dataKey === "bandBase") return [null, null];
                if (item.dataKey === "bandRange") {
                  const payload = item.payload as { bandBase?: number | null; bandRange?: number | null } | undefined;
                  if (payload?.bandBase != null && payload?.bandRange != null) {
                    return [`${formatKwh(payload.bandBase)} – ${formatKwh(payload.bandBase + payload.bandRange)}`, String(name)];
                  }
                }
                return [formatKwh(typeof value === "number" ? value : null), String(name)];
              }} />
            <Legend />
            <Area dataKey="bandBase" stackId="peer-band" stroke="none" fill="#00E5FF" fillOpacity={0} name="Peer range base" legendType="none" connectNulls={false} />
            <Area dataKey="bandRange" stackId="peer-band" stroke="none" fill="#00E5FF" fillOpacity={0.16} name="Peer 25th–75th percentile" connectNulls={false} />
            <Line dataKey="peer" name="Peer median" stroke="#8E98B3" strokeWidth={2} strokeDasharray="4 4" dot={false} connectNulls={false} />
            <Line dataKey="meter" name="Meter use" stroke="#9CE62E" strokeWidth={2.5} dot={false} connectNulls={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <p className="chart-note">Missing days are shown as gaps. The shaded band is the peer 25th–75th percentile.</p>
    </section>

    <section className="detail-section"><h3>Reasons</h3><ReasonChips reasons={detail.reasons} /></section>
    <section className="detail-section"><h3>Features</h3>
      <div className="feature-table-wrap"><table className="feature-table"><tbody>
        {Object.entries(detail.features).map(([name, value]) => <tr key={name}><th scope="row">{name.replace(/_/g, " ")}</th>
          <td>{name === "mean_kwh" && typeof value === "number" ? formatKwh(value) : formatFeature(value)}</td></tr>)}
      </tbody></table></div>
    </section>
    <FeedbackButtons key={detail.meter_id} meterId={detail.meter_id} feedbackHistory={detail.feedback_history ?? []} />
  </aside>;
}
