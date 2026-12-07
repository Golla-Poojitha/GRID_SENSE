import type { ApiError } from "../../api/client";

export function LoadingState({ label }: { label: string }) {
  return <div className="ops-state" role="status"><span className="ops-spinner" aria-hidden="true" />{label}</div>;
}

export function EmptyState({ children }: { children: string }) {
  return <div className="ops-state ops-empty">{children}</div>;
}

function isUnavailable(error: ApiError): boolean {
  return error.code === "service_unavailable" || [0, 502, 503, 504].includes(error.status);
}

export function ErrorState({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  const degraded = isUnavailable(error);
  return <div className={`ops-state ${degraded ? "ops-degraded" : "ops-error"}`} role="alert">
    <strong>{degraded ? "Operations service unavailable" : `Request failed: ${error.code}`}</strong>
    {!degraded && <span>{error.message}</span>}
    {degraded && <span>The Operations service could not respond. Try again shortly.</span>}
    <small>Code: {error.code} · Request ID: {error.requestId || "unavailable"}</small>
    {onRetry && <button type="button" className="ops-button ops-button-subtle" onClick={onRetry}>Try again</button>}
  </div>;
}
