import type { ApiError } from "../../api/client";

type RetryProps = { error: ApiError; onRetry?: () => void };

export function LoadingState({ label }: { label: string }) {
  return (
    <div className="forecast-state-card" role="status">
      <span className="forecast-spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorState({ error, onRetry }: RetryProps) {
  const message =
    error.status === 401
      ? "Please log in"
      : error.status === 403
        ? "Your role cannot see this"
        : error.message;

  return (
    <div className="forecast-state-card forecast-state-error" role="alert">
      <strong>Could not load forecast data</strong>
      <span>{message}</span>
      <small>Request ID: {error.requestId || "unavailable"}</small>
      {onRetry && (
        <button type="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function DegradedState({ error, onRetry }: RetryProps) {
  return (
    <div className="forecast-state-card forecast-state-degraded" role="alert">
      <strong>Forecast service is not reachable or not ready. Try again shortly.</strong>
      <small>Request ID: {error.requestId || "unavailable"}</small>
      {onRetry && (
        <button type="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  children = "No forecasts available for this selection yet.",
}: {
  children?: string;
}) {
  return <div className="forecast-state-card forecast-state-empty">{children}</div>;
}

export function ApiState({ error, onRetry }: RetryProps) {
  return error.code === "service_unavailable" || error.code === "service_not_ready" ? (
    <DegradedState error={error} onRetry={onRetry} />
  ) : (
    <ErrorState error={error} onRetry={onRetry} />
  );
}
