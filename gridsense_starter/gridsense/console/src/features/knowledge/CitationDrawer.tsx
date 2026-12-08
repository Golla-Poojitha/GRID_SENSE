import type { Citation } from "./types";

export function CitationDrawer({
  citation,
  onClose,
}: {
  citation: Citation | null;
  onClose: () => void;
}) {
  if (!citation) return null;

  return (
    <aside
      className="knowledge-drawer"
      aria-label="Citation source details"
      role="region"
    >
      <div className="knowledge-drawer-header">
        <div>
          <span className="knowledge-eyebrow">Verified Source Passage</span>
          <h3>{citation.document}</h3>
        </div>
        <button
          type="button"
          className="knowledge-btn-secondary"
          onClick={onClose}
          aria-label="Close source drawer"
        >
          Close
        </button>
      </div>

      <dl className="knowledge-drawer-meta">
        <div>
          <dt>Section</dt>
          <dd>{citation.section}</dd>
        </div>
        <div>
          <dt>Page</dt>
          <dd>Page {citation.page}</dd>
        </div>
        {citation.version && (
          <div>
            <dt>Version</dt>
            <dd>v{citation.version}</dd>
          </div>
        )}
        {citation.status && (
          <div>
            <dt>Status</dt>
            <dd>
              <span
                className={
                  citation.status === "current"
                    ? "knowledge-status-badge current"
                    : "knowledge-status-badge superseded"
                }
              >
                {citation.status}
              </span>
            </dd>
          </div>
        )}
        <div>
          <dt>Relevance score</dt>
          <dd>{citation.score.toFixed(4)}</dd>
        </div>
      </dl>

      <div className="knowledge-snippet-box">
        <span className="knowledge-eyebrow">Retrieved Snippet</span>
        <blockquote>{citation.snippet}</blockquote>
      </div>
    </aside>
  );
}
