import type { ApiError } from "../../api/client";

export function describeKnowledgeError(error: ApiError): {
  title: string;
  detail: string;
  degraded: boolean;
} {
  if (error.status === 401) {
    return {
      title: "Sign in required",
      detail: "Please log in with an engineer or operator account to query GridSense documents.",
      degraded: false,
    };
  }
  if (error.status === 403) {
    return {
      title: "Access restricted",
      detail: "Your role cannot perform this Knowledge Assistant action.",
      degraded: false,
    };
  }
  if (error.status === 0 || error.status === 502 || error.status === 503 || error.status === 504) {
    return {
      title: "Knowledge service unavailable (degraded)",
      detail: "Knowledge service is not reachable or not ready. Consult local SOP manuals directly.",
      degraded: true,
    };
  }
  return {
    title: "Request failed",
    detail: error.message || "Could not complete request.",
    degraded: false,
  };
}

export function KnowledgeErrorBanner({
  error,
  onRetry,
}: {
  error: ApiError;
  onRetry?: () => void;
}) {
  const info = describeKnowledgeError(error);
  return (
    <div
      className={info.degraded ? "knowledge-banner knowledge-banner-degraded" : "knowledge-banner knowledge-banner-error"}
      role="alert"
    >
      <div>
        <strong>{info.title}</strong>
        <p>{info.detail}</p>
        {error.requestId && (
          <span className="knowledge-request-id">Request ID: {error.requestId}</span>
        )}
      </div>
      {onRetry && (
        <button type="button" className="knowledge-btn-secondary" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function KnowledgeLoadingSkeleton({ label = "Retrieving and verifying evidence…" }: { label?: string }) {
  return (
    <div className="knowledge-skeleton" role="status" aria-live="polite">
      <div className="knowledge-skeleton-line wide" />
      <div className="knowledge-skeleton-line medium" />
      <div className="knowledge-skeleton-line short" />
      <span className="knowledge-skeleton-label">{label}</span>
    </div>
  );
}

export function KnowledgeEmptyState({ onPickExample }: { onPickExample: (q: string) => void }) {
  const examples = [
    "What immediate actions does the feeder trip response procedure require?",
    "What are the safety hazard crew arrival targets in urban and rural areas?",
    "What action is required when transformer silica gel changes colour?",
    "Who will win next year's national election?",
  ];
  return (
    <div className="knowledge-empty">
      <h2>Ask a technical or regulatory question</h2>
      <p>
        Answers are grounded strictly in current GridSense SOPs, standards, and maintenance guides
        with page-level citations. Unverified or out-of-corpus questions are explicitly refused.
      </p>
      <div className="knowledge-example-chips">
        {examples.map((ex) => (
          <button
            key={ex}
            type="button"
            className="knowledge-example-chip"
            onClick={() => onPickExample(ex)}
          >
            {ex}
          </button>
        ))}
      </div>
    </div>
  );
}
