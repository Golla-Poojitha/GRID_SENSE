import { useRef, useState, type FormEvent } from "react";
import { useDocumentsQuery, useIngestDocumentMutation } from "./api";
import { KnowledgeErrorBanner, KnowledgeLoadingSkeleton } from "./StateViews";

export function DocumentsTab({ canManageDocuments = true }: { canManageDocuments?: boolean } = {}) {
  const docsQuery = useDocumentsQuery(true);
  const ingestMutation = useIngestDocumentMutation();
  const csvInputRef = useRef<HTMLInputElement | null>(null);

  const [docId, setDocId] = useState("");
  const [title, setTitle] = useState("");
  const [version, setVersion] = useState("2.0");
  const [effective, setEffective] = useState("2024-10-01");
  const [docType, setDocType] = useState("SOP");
  const [text, setText] = useState("");
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);

  function handleRequestIngest(event: FormEvent) {
    event.preventDefault();
    setConfirmOpen(true);
  }

  async function handleConfirmIngest() {
    let csv_base64: string | undefined;
    if (csvFile) {
      const bytes = new Uint8Array(await csvFile.arrayBuffer());
      let binary = "";
      for (const byte of bytes) binary += String.fromCharCode(byte);
      csv_base64 = btoa(binary);
    }
    ingestMutation.mutate({
        doc_id: docId.trim() || undefined,
        title: title.trim(),
        version: version.trim(),
        effective: effective.trim(),
        doc_type: csvFile ? "DATA" : docType,
        ...(csvFile ? { csv_base64, csv_filename: csvFile.name } : { text: text.trim() }),
      }, {
        onSuccess: () => {
          setConfirmOpen(false);
          setDocId("");
          setTitle("");
          setText("");
          setCsvFile(null);
          if (csvInputRef.current) csvInputRef.current.value = "";
        },
      },
    );
  }

  return (
    <div className="knowledge-docs-layout">
      <section className="knowledge-card" aria-label="Indexed corpus">
        <div className="knowledge-card-header">
          <div>
            <h2>Document Corpus &amp; Lifecycle</h2>
            <p>Superseded versions are excluded from default retrieval to prevent stale citations.</p>
          </div>
          <button
            type="button"
            className="knowledge-btn-secondary"
            onClick={() => void docsQuery.refetch()}
            disabled={docsQuery.isFetching}
          >
            Refresh
          </button>
        </div>

        {docsQuery.isLoading && <KnowledgeLoadingSkeleton label="Loading indexed documents…" />}
        {docsQuery.error && (
          <KnowledgeErrorBanner
            error={docsQuery.error}
            onRetry={() => void docsQuery.refetch()}
          />
        )}

        {docsQuery.data && docsQuery.data.items.length === 0 && (
          <p className="knowledge-muted">No documents are currently indexed.</p>
        )}

        {docsQuery.data && docsQuery.data.items.length > 0 && (
          <div className="knowledge-table-wrap">
            <table className="knowledge-table">
              <thead>
                <tr>
                  <th>Doc ID</th>
                  <th>Title</th>
                  <th>Version</th>
                  <th>Effective</th>
                  <th>Status</th>
                  <th>Chunks</th>
                </tr>
              </thead>
              <tbody>
                {docsQuery.data.items.map((doc) => (
                  <tr key={`${doc.doc_id}-${doc.version}`}>
                    <td><code>{doc.doc_id}</code></td>
                    <td>{doc.title}</td>
                    <td>v{doc.version}</td>
                    <td>{doc.effective}</td>
                    <td>
                      <span
                        className={
                          doc.status === "current"
                            ? "knowledge-status-badge current"
                            : "knowledge-status-badge superseded"
                        }
                      >
                        {doc.status}
                      </span>
                    </td>
                    <td>{doc.chunk_count ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {canManageDocuments && <section className="knowledge-card" aria-label="Ingest or amend document">
        <h2>Ingest / Amend Document (Admin)</h2>
        <p className="knowledge-muted">
          Ingesting a newer version of an existing Document ID automatically marks older versions as
          superseded.
        </p>

        {ingestMutation.error && <KnowledgeErrorBanner error={ingestMutation.error} />}
        {ingestMutation.isSuccess && (
          <div className="knowledge-banner knowledge-banner-success" role="status">
            Indexed <strong>{ingestMutation.data.doc_id} v{ingestMutation.data.version}</strong> ({ingestMutation.data.status}).
          </div>
        )}

        <form className="knowledge-ingest-form" onSubmit={handleRequestIngest}>
          <div className="knowledge-form-row">
            <label>
              <span>Doc ID (optional)</span>
              <input
                value={docId}
                onChange={(e) => setDocId(e.target.value)}
                placeholder="e.g. SOP-06"
              />
            </label>
            <label>
              <span>Type</span>
              <select value={docType} onChange={(e) => setDocType(e.target.value)}>
                <option value="SOP">SOP</option>
                <option value="STD">STD</option>
                <option value="GUIDE">GUIDE</option>
              </select>
            </label>
            <label>
              <span>Version</span>
              <input
                value={version}
                onChange={(e) => setVersion(e.target.value)}
                required
              />
            </label>
            <label>
              <span>Effective date</span>
              <input
                value={effective}
                onChange={(e) => setEffective(e.target.value)}
                placeholder="YYYY-MM-DD"
                required
              />
            </label>
          </div>
          <label>
            <span>Title</span>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Planned Maintenance Notification"
              minLength={2}
              required
            />
          </label>
          <label>
            <span>Or index CSV data (UTF-8, up to 5 MB and 10,000 rows)</span>
            <input ref={csvInputRef} type="file" accept=".csv,text/csv" onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)} />
          </label>
          <label>
            <span>Document Text (numbered sections preserved)</span>
            <textarea
              rows={5}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={"1. Notice\n1.1 Affected consumers must be notified at least 72 hours in advance."}
              required={!csvFile}
              disabled={Boolean(csvFile)}
            />
          </label>

          {!confirmOpen ? (
            <button
              type="submit"
              className="knowledge-btn-primary"
              disabled={ingestMutation.isPending}
            >
              Review &amp; Ingest
            </button>
          ) : (
            <div className="knowledge-confirm-box" role="alertdialog" aria-label="Confirm document ingestion">
              <p>
                Confirm indexing <strong>{docId || title} v{version}</strong>? Any older current
                version of the same Document ID will be marked <strong>superseded</strong>.
              </p>
              <div className="knowledge-confirm-actions">
                <button
                  type="button"
                  className="knowledge-btn-primary"
                  onClick={handleConfirmIngest}
                  disabled={ingestMutation.isPending}
                >
                  {ingestMutation.isPending ? "Indexing…" : "Confirm Ingestion"}
                </button>
                <button
                  type="button"
                  className="knowledge-btn-secondary"
                  onClick={() => setConfirmOpen(false)}
                  disabled={ingestMutation.isPending}
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </form>
      </section>}
    </div>
  );
}
