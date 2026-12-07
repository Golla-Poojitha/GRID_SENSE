import { formatKw, formatSkillPct, formatWapePct } from "./format";
import { ApiState, LoadingState } from "./StateViews";
import type { AccuracyOut } from "./types";
import type { ApiError } from "../../api/client";

type Props = {
  accuracy: AccuracyOut | undefined;
  isPending: boolean;
  isError: boolean;
  error: ApiError | null;
  onRetry: () => void;
};

const BASELINE_LABELS: Record<string, string> = {
  ridge: "Regularized Ridge",
  naive_last_week: "Same-hour last week",
  naive_yesterday: "Same-hour yesterday",
};

export default function AccuracyPanel({ accuracy, isPending, isError, error, onRetry }: Props) {
  if (isPending) {
    return (
      <section className="forecast-card">
        <LoadingState label="Loading accuracy and baseline benchmarks…" />
      </section>
    );
  }
  if (isError && error) {
    return (
      <section className="forecast-card">
        <ApiState error={error} onRetry={onRetry} />
      </section>
    );
  }
  if (!accuracy) return null;

  const lastWeekMae = accuracy.baselines.naive_last_week?.mae;
  const ridgeMae = accuracy.baselines.ridge?.mae;

  return (
    <section className="forecast-card" aria-labelledby="accuracy-heading">
      <div className="forecast-card-head">
        <div>
          <span className="forecast-eyebrow">Rolling-origin &amp; operational evaluation ({accuracy.window})</span>
          <h2 id="accuracy-heading">Accuracy vs. Baselines</h2>
        </div>
        <span className="forecast-model-pill">{accuracy.model_version}</span>
      </div>

      <div className="forecast-kpi-row">
        <div className="forecast-kpi">
          <span>WAPE</span>
          <strong>{formatWapePct(accuracy.wape)}</strong>
        </div>
        <div className="forecast-kpi">
          <span>MAE</span>
          <strong>{formatKw(accuracy.mae)}</strong>
        </div>
        <div className="forecast-kpi">
          <span>RMSE</span>
          <strong>{formatKw(accuracy.rmse)}</strong>
        </div>
        <div className="forecast-kpi">
          <span>Skill vs. Last Week</span>
          <strong>{formatSkillPct(accuracy.mae, lastWeekMae)}</strong>
        </div>
        <div className="forecast-kpi">
          <span>Skill vs. Ridge</span>
          <strong>{formatSkillPct(accuracy.mae, ridgeMae)}</strong>
        </div>
      </div>

      <div className="forecast-split-tables">
        <div>
          <h3>Baseline comparison</h3>
          <table className="forecast-table">
            <thead>
              <tr>
                <th scope="col">Model</th>
                <th scope="col">WAPE</th>
                <th scope="col">MAE</th>
                <th scope="col">RMSE</th>
              </tr>
            </thead>
            <tbody>
              <tr className="forecast-selected-row">
                <td><strong>Active ({accuracy.model_version})</strong></td>
                <td className="num">{formatWapePct(accuracy.wape)}</td>
                <td className="num">{formatKw(accuracy.mae)}</td>
                <td className="num">{formatKw(accuracy.rmse)}</td>
              </tr>
              {Object.entries(accuracy.baselines).map(([key, metrics]) => (
                <tr key={key}>
                  <td>{BASELINE_LABELS[key] ?? key}</td>
                  <td className="num">{formatWapePct(metrics.wape)}</td>
                  <td className="num">{formatKw(metrics.mae)}</td>
                  <td className="num">{formatKw(metrics.rmse)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {accuracy.slices && Object.keys(accuracy.slices).length > 0 && (
          <div>
            <h3>Error by day type</h3>
            <table className="forecast-table">
              <thead>
                <tr>
                  <th scope="col">Slice</th>
                  <th scope="col">WAPE</th>
                  <th scope="col">MAE</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(accuracy.slices).map(([sliceName, metrics]) => (
                  <tr key={sliceName}>
                    <td className="cap">{sliceName}</td>
                    <td className="num">{formatWapePct(metrics.wape)}</td>
                    <td className="num">{formatKw(metrics.mae)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
