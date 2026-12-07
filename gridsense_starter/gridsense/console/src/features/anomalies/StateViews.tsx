import type { ApiError } from "../../api/client";

type RetryProps = { error: ApiError; onRetry?: () => void };

export function LoadingState({ label }: { label: string }) {
  return <div className="state-card" role="status"><span className="spinner" aria-hidden="true" />{label}</div>;
}

export function ErrorState({ error, onRetry }: RetryProps) {
  const message = error.status === 401 ? "Please log in" : error.status === 403 ? "Your role cannot see this" : error.message;
  return <div className="state-card state-error" role="alert">
    <strong>Could not load anomaly data</strong>
    <span>{message}</span>
    <small>Request ID: {error.requestId || "unavailable"}</small>
    {onRetry && <button type="button" onClick={onRetry}>Try again</button>}
  </div>;
}

export function DegradedState({ error, onRetry }: RetryProps) {
  return <div className="state-card state-degraded" role="alert">
    <strong>Anomaly service is not reachable or not ready. Try again shortly.</strong>
    <small>Request ID: {error.requestId || "unavailable"}</small>
    {onRetry && <button type="button" onClick={onRetry}>Try again</button>}
  </div>;
}

export function EmptyState({ children = "No meters match these filters" }: { children?: string }) {
  return <div className="state-card state-empty">{children}</div>;
}

export function ApiState({ error, onRetry }: RetryProps) {
  return error.code === "service_unavailable" || error.code === "service_not_ready"
    ? <DegradedState error={error} onRetry={onRetry} />
    : <ErrorState error={error} onRetry={onRetry} />;
}
