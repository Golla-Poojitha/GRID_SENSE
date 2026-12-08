import { useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ApiError } from "../../api/client";
import { askKnowledge, fetchModelReport, fetchSkills, streamKnowledgeAnswer } from "./api";
import { CitationDrawer } from "./CitationDrawer";
import { DocumentsTab } from "./DocumentsTab";
import {
  KnowledgeEmptyState,
  KnowledgeErrorBanner,
  KnowledgeLoadingSkeleton,
} from "./StateViews";
import type { Answer, Citation, FeedbackChoice, ModelReport } from "./types";
import "./knowledge.css";

type ActiveTab = "ask" | "documents";

export default function KnowledgeAssistant() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("ask");
  const [question, setQuestion] = useState("");
  const [docType, setDocType] = useState("");
  const [useStreaming, setUseStreaming] = useState(true);

  const [busy, setBusy] = useState(false);
  const [streamStage, setStreamStage] = useState("");
  const [streamedText, setStreamedText] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);

  const [pendingFeedback, setPendingFeedback] = useState<FeedbackChoice | null>(null);
  const [submittedFeedback, setSubmittedFeedback] = useState<FeedbackChoice | null>(null);
  const skillsQuery = useQuery({ queryKey: ["knowledge", "skills"], queryFn: fetchSkills, retry: false });
  const [modelReport, setModelReport] = useState<ModelReport | null>(null);
  const [reportError, setReportError] = useState("");
  const [reportBusy, setReportBusy] = useState(false);

  const abortRef = useRef<AbortController | null>(null);

  async function runQuery(queryText: string) {
    const trimmed = queryText.trim();
    if (trimmed.length < 2) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setBusy(true);
    setError(null);
    setAnswer(null);
    setStreamedText("");
    setStreamStage("retrieving");
    setSelectedCitation(null);
    setPendingFeedback(null);
    setSubmittedFeedback(null);

    try {
      if (useStreaming) {
        const finalAns = await streamKnowledgeAnswer(
          trimmed,
          docType,
          (evt) => {
            if (evt.event === "status") {
              setStreamStage(evt.data.stage);
            } else if (evt.event === "token") {
              setStreamedText((prev) => prev + evt.data.delta);
            } else if (evt.event === "done") {
              setAnswer(evt.data);
            }
          },
          controller.signal,
        );
        setAnswer(finalAns);
      } else {
        const filters = docType ? { doc_type: docType } : {};
        const res = await askKnowledge(trimmed, filters);
        setAnswer(res);
      }
    } catch (cause) {
      if (controller.signal.aborted) {
        setStreamStage("cancelled");
        return;
      }
      setError(cause as ApiError);
    } finally {
      setBusy(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void runQuery(question);
  }

  function handleCancelStream() {
    abortRef.current?.abort();
    setBusy(false);
  }

  function handlePickExample(example: string) {
    setQuestion(example);
    void runQuery(example);
  }

  function handleConfirmFeedback() {
    if (!pendingFeedback) return;
    setSubmittedFeedback(pendingFeedback);
    setPendingFeedback(null);
  }

  const isLlmDegraded =
    answer?.refused === true && answer.reason === "llm_provider_unavailable";

  return (
    <main className="knowledge-page">
      <header className="knowledge-heading">
        <div>
          <span className="knowledge-eyebrow">Grounded Regulatory &amp; SOP Retrieval</span>
          <h1>Knowledge Assistant</h1>
          <p>
            Hybrid FAISS + BM25 search over current GridSense procedures with mandatory page
            citations and refusal guardrails.
          </p>
        </div>

        <div className="knowledge-provenance-chips">
          {answer?.index_version && (
            <span className="knowledge-provenance-chip">
              Index: <strong>{answer.index_version}</strong>
            </span>
          )}
          {answer?.model && (
            <span className="knowledge-provenance-chip">
              Model: <strong>{answer.model}</strong>
            </span>
          )}
          <div className="knowledge-tab-group" role="tablist" aria-label="Knowledge sections">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "ask"}
              className={activeTab === "ask" ? "knowledge-tab active" : "knowledge-tab"}
              onClick={() => setActiveTab("ask")}
            >
              Ask Assistant
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "documents"}
              className={activeTab === "documents" ? "knowledge-tab active" : "knowledge-tab"}
              onClick={() => setActiveTab("documents")}
            >
              Document Corpus
            </button>
          </div>
        </div>
      </header>

      {activeTab === "documents" ? (
        <DocumentsTab />
      ) : (
        <>
          {skillsQuery.data && <section className="knowledge-card" aria-label="Available assistant skills">
            <div className="knowledge-card-header"><h2>Available skills · {skillsQuery.data.role}</h2></div>
            <div className="knowledge-citation-chips">
              {skillsQuery.data.skills.map((skill) => <span className="knowledge-status-badge current" key={skill.id}>
                {skill.label} · {skill.mode.replace(/_/g, " ")}
              </span>)}
            </div>
            {skillsQuery.data.skills.some((skill) => skill.id === "model_report") && <button type="button"
              className="knowledge-btn-secondary" disabled={reportBusy} onClick={() => {
                setReportBusy(true); setReportError("");
                void fetchModelReport().then(setModelReport).catch((err: ApiError) => setReportError(err.message)).finally(() => setReportBusy(false));
              }}>{reportBusy ? "Generating report…" : "Generate forecast & anomaly report"}</button>}
            {reportError && <p className="knowledge-refusal-reason" role="alert">{reportError}</p>}
            {modelReport && <section aria-label="Forecast and anomaly model report">
              <p>{modelReport.caveat}</p>
              <pre>{JSON.stringify({ forecast_model: modelReport.forecast_model, forecast: modelReport.forecast,
                anomaly_model: modelReport.anomaly_model, anomalies: modelReport.anomalies }, null, 2)}</pre>
            </section>}
          </section>}
          <form className="knowledge-query-bar" onSubmit={handleSubmit} aria-label="Ask Knowledge Assistant">
            <div className="knowledge-input-group">
              <label htmlFor="knowledge-question" className="knowledge-sr-only">
                Technical question
              </label>
              <input
                id="knowledge-question"
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask about feeder trips, safety hazards, restoration targets, meter inspection…"
                minLength={2}
                maxLength={2000}
                required
              />
            </div>

            <label className="knowledge-select-label">
              <span>Doc type</span>
              <select value={docType} onChange={(e) => setDocType(e.target.value)}>
                <option value="">All current</option>
                <option value="SOP">SOP</option>
                <option value="STD">STD</option>
                <option value="GUIDE">GUIDE</option>
              </select>
            </label>

            <label className="knowledge-checkbox-label">
              <input
                type="checkbox"
                checked={useStreaming}
                onChange={(e) => setUseStreaming(e.target.checked)}
              />
              <span>Stream (SSE)</span>
            </label>

            {busy ? (
              <button
                type="button"
                className="knowledge-btn-secondary"
                onClick={handleCancelStream}
              >
                Cancel
              </button>
            ) : (
              <button
                type="submit"
                className="knowledge-btn-primary"
                disabled={question.trim().length < 2}
              >
                Ask
              </button>
            )}
          </form>

          {error && (
            <KnowledgeErrorBanner error={error} onRetry={() => void runQuery(question)} />
          )}

          {isLlmDegraded && (
            <div className="knowledge-banner knowledge-banner-degraded" role="status">
              <strong>Language model provider degraded:</strong> The LLM upstream is unreachable.
              Consult the Document Corpus tab directly.
            </div>
          )}

          {busy && !streamedText && (
            <KnowledgeLoadingSkeleton
              label={
                streamStage === "verified"
                  ? "Streaming verified answer…"
                  : "Retrieving, reranking, and verifying citations…"
              }
            />
          )}

          {busy && streamedText && (
            <section className="knowledge-card" aria-live="polite">
              <span className="knowledge-eyebrow">Streaming verified answer…</span>
              <p className="knowledge-answer-text">{streamedText}</p>
            </section>
          )}

          {!busy && !error && !answer && (
            <KnowledgeEmptyState onPickExample={handlePickExample} />
          )}

          {!busy && answer && (
            <div className="knowledge-result-grid">
              <section
                className={
                  answer.refused
                    ? "knowledge-card knowledge-refusal-card"
                    : "knowledge-card knowledge-answer-card"
                }
                aria-label={answer.refused ? "Refused answer" : "Grounded answer"}
              >
                <div className="knowledge-card-header">
                  <span
                    className={
                      answer.refused
                        ? "knowledge-status-badge superseded"
                        : "knowledge-status-badge current"
                    }
                  >
                    {answer.refused ? "Refused · Insufficient Evidence" : "Grounded & Cited"}
                  </span>
                  <span className="knowledge-muted">
                    {answer.index_version}
                    {answer.prompt_version ? ` · ${answer.prompt_version}` : ""}
                  </span>
                </div>

                <p className="knowledge-answer-text">{answer.answer}</p>

                {answer.refused && answer.reason && (
                  <p className="knowledge-refusal-reason">
                    <strong>Reason:</strong> {answer.reason}
                  </p>
                )}

                {!answer.refused && answer.citations.length > 0 && (
                  <div className="knowledge-citations-block">
                    <span className="knowledge-eyebrow">
                      Sources ({answer.citations.length}) — click to inspect exact passage
                    </span>
                    <div className="knowledge-citation-chips">
                      {answer.citations.map((c, idx) => {
                        const isSelected =
                          selectedCitation?.document === c.document &&
                          selectedCitation?.section === c.section &&
                          selectedCitation?.page === c.page;
                        return (
                          <button
                            key={`${c.document}-${c.section}-${c.page}-${idx}`}
                            type="button"
                            className={
                              isSelected
                                ? "knowledge-citation-chip active"
                                : "knowledge-citation-chip"
                            }
                            onClick={() => setSelectedCitation(c)}
                          >
                            <strong>{c.doc_id ?? c.document}</strong>
                            {c.version ? ` v${c.version}` : ""} · {c.section} · p.{c.page}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                <div className="knowledge-feedback-bar">
                  {submittedFeedback ? (
                    <span className="knowledge-muted" role="status">
                      Feedback recorded ({submittedFeedback === "helpful" ? "Helpful" : "Needs improvement"}). Thank you.
                    </span>
                  ) : pendingFeedback ? (
                    <div className="knowledge-confirm-inline" role="alertdialog" aria-label="Confirm feedback">
                      <span>
                        Submit <strong>{pendingFeedback === "helpful" ? "Helpful" : "Needs improvement"}</strong>?
                      </span>
                      <button
                        type="button"
                        className="knowledge-btn-primary"
                        onClick={handleConfirmFeedback}
                      >
                        Confirm
                      </button>
                      <button
                        type="button"
                        className="knowledge-btn-secondary"
                        onClick={() => setPendingFeedback(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <>
                      <span className="knowledge-muted">Was this response accurate?</span>
                      <button
                        type="button"
                        className="knowledge-btn-secondary"
                        onClick={() => setPendingFeedback("helpful")}
                      >
                        Helpful
                      </button>
                      <button
                        type="button"
                        className="knowledge-btn-secondary"
                        onClick={() => setPendingFeedback("not_helpful")}
                      >
                        Needs improvement
                      </button>
                    </>
                  )}
                </div>
              </section>

              <CitationDrawer
                citation={selectedCitation}
                onClose={() => setSelectedCitation(null)}
              />
            </div>
          )}
        </>
      )}
    </main>
  );
}
