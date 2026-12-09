import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatIstDateTime, formatIstHourTick, formatKw } from "./format";
import type { ActualPoint, HourPoint } from "./types";

type Props = {
  feederId: string;
  points: HourPoint[];
  actuals?: ActualPoint[];
  ratedKw?: number | null;
};

type ChartDatum = {
  ts: string;
  predicted_kw: number | null;
  actual_kw: number | null;
  bandBase: number | null;
  bandRange: number | null;
};

export default function ForecastChart({ feederId, points, actuals = [], ratedKw }: Props) {
  const hasIntervals = points.some((p) => p.p10_kw != null && p.p90_kw != null);
  const hasActuals = actuals.some((p) => p.actual_kw != null) || points.some((p) => p.actual_kw != null);

  let peakPoint: HourPoint | null = null;
  for (const pt of points) {
    if (!peakPoint || pt.predicted_kw > peakPoint.predicted_kw) {
      peakPoint = pt;
    }
  }

  const dataByTimestamp = new Map<string, ChartDatum>();
  for (const actual of actuals) {
    dataByTimestamp.set(actual.target_ts, {
      ts: actual.target_ts,
      predicted_kw: null,
      actual_kw: actual.actual_kw,
      bandBase: null,
      bandRange: null,
    });
  }
  for (const p of points) {
    const low = p.p10_kw ?? null;
    const high = p.p90_kw ?? null;
    const datum = dataByTimestamp.get(p.target_ts) ?? {
      ts: p.target_ts,
      predicted_kw: null,
      actual_kw: null,
      bandBase: null,
      bandRange: null,
    };
    datum.predicted_kw = p.predicted_kw;
    datum.actual_kw = p.actual_kw ?? datum.actual_kw;
    datum.bandBase = low;
    datum.bandRange = low != null && high != null ? Math.max(0, high - low) : null;
    dataByTimestamp.set(p.target_ts, datum);
  }
  const data = Array.from(dataByTimestamp.values()).sort(
    (left, right) => Date.parse(left.ts) - Date.parse(right.ts),
  );

  return (
    <section className="forecast-card" aria-labelledby="forecast-chart-heading">
      <div className="forecast-card-head">
        <div>
          <span className="forecast-eyebrow">Hourly demand trajectory (Asia/Kolkata)</span>
          <h2 id="forecast-chart-heading">{feederId} · Actual vs. Forecast</h2>
        </div>
        {peakPoint && (
          <div className="forecast-peak-pill" aria-label="Predicted peak">
            Peak {formatKw(peakPoint.predicted_kw)} at {formatIstHourTick(peakPoint.target_ts)}
          </div>
        )}
      </div>

      <div className="forecast-chart-wrap">
        <ResponsiveContainer width="100%" height={300}>
          <ComposedChart data={data} margin={{ top: 14, right: 18, bottom: 10, left: 6 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.07)" vertical={false} />
            <XAxis
              dataKey="ts"
              tickFormatter={formatIstHourTick}
              tick={{ fill: "#8E98B3", fontSize: 11 }}
              minTickGap={28}
            />
            <YAxis
              label={{
                value: "Power (kW)",
                angle: -90,
                position: "insideLeft",
                fill: "#8E98B3",
                fontSize: 11,
              }}
              tick={{ fill: "#8E98B3", fontSize: 11 }}
            />
            <Tooltip
              labelFormatter={(label) => `${formatIstDateTime(String(label))} IST`}
              formatter={(value, name, item) => {
                if (item.dataKey === "bandBase") return [null, null];
                if (item.dataKey === "bandRange") {
                  const payload = item.payload as ChartDatum | undefined;
                  if (payload?.bandBase != null && payload?.bandRange != null) {
                    return [`${formatKw(payload.bandBase)} – ${formatKw(payload.bandBase + payload.bandRange)}`, String(name)];
                  }
                }
                return [formatKw(typeof value === "number" ? value : null), String(name)];
              }}
            />
            <Legend />
            {hasIntervals && (
              <>
                <Area
                  dataKey="bandBase"
                  stackId="interval"
                  stroke="none"
                  fill="#dbeafe"
                  fillOpacity={0}
                  name="P10 base"
                  legendType="none"
                  connectNulls={false}
                />
                <Area
                  dataKey="bandRange"
                  stackId="interval"
                  stroke="none"
                  fill="#00E5FF"
                  fillOpacity={0.16}
                  name="P10–P90 interval"
                  connectNulls={false}
                />
              </>
            )}
            {ratedKw != null && ratedKw > 0 && (
              <ReferenceLine
                y={ratedKw}
                stroke="#FBBF24"
                strokeDasharray="4 4"
                label={{ value: `Rated ${ratedKw} kW`, fill: "#FBBF24", fontSize: 11, position: "insideTopRight" }}
              />
            )}
            {hasActuals && (
              <Line
                dataKey="actual_kw"
                name="Actual (kW)"
                stroke="#00E5FF"
                strokeWidth={2.5}
                dot={false}
                connectNulls={false}
              />
            )}
            <Line
              dataKey="predicted_kw"
              name="Forecast (kW)"
              stroke="#9CE62E"
              strokeWidth={2.5}
              strokeDasharray="6 4"
              dot={false}
              connectNulls={false}
            />
            {peakPoint && (
              <ReferenceDot
                x={peakPoint.target_ts}
                y={peakPoint.predicted_kw}
                r={5.5}
                fill="#FBBF24"
                stroke="#090B14"
                strokeWidth={2}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <p className="forecast-chart-note">
        Solid line = observed actuals (when available); dashed line = model forecast; gold marker = predicted peak. Missing hours stay blank rather than zero-filled.
      </p>
    </section>
  );
}
