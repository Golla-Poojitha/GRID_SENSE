import { useRef, useState, type FormEvent } from "react";
import type { ApiError } from "../../api/client";
import { RichText } from "../../shared/RichText";
import { streamKnowledgeAnswer } from "./api";
import { CitationDrawer } from "./CitationDrawer";
import { KnowledgeEmptyState, KnowledgeErrorBanner, KnowledgeLoadingSkeleton } from "./StateViews";
import type { Answer, Citation } from "./types";

export function GroundedQaTab() {
  const [question, setQuestion] = useState("");
  const [docType, setDocType] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [stage, setStage] = useState<string>("");
  const [streamedText, setStreamedText] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);
  const [feedback, setFeedback] = useState<"helpful" | "not_helpful" | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  async function runQuery(text: string) {
    const trimmed = text.trim();
    if (trimmed.length < 3 || streaming) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setStreaming(true);
    setStage("retrieving");
    setStreamedText("");
    setAnswer(null);
    setError(null);
    setSelectedCitation(null);
    setFeedback(null);

    try {
      const verified = await streamKnowledgeAnswer(
        trimmed,
        docType,
        (evt) => {
          if (evt.event === "status") {
            setStage(evt.data.stage);
          } else if (evt.event === "token") {
            setStreamedText((prev) => prev + evt.data.delta);
          } else if (evt.event === "done") {
            setAnswer(evt.data);
          }
        },
        controller.signal,
      );
      setAnswer(verified);
    } catch (cause) {
      if (controller.signal.aborted) {
        setStage("cancelled");
      } else {
        setError(cause as ApiError);
      }
    } finally {
      setStreaming(false);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void runQuery(question);
  }

  return (
    <section className="knowledge-card" aria-label="Grounded regulation Q&A">
      <header className="knowledge-card-header">
        <div>
          <h2>Grounded SOP &amp; Regulation Q&amp;A</h2>
          <p>
            Streams verified answers from current GridSense documents with clickable page citations, or explicitly refuses when evidence is insufficient.
          </p>
        </div>
        {answer?.index_version && (
          <span className="knowledge-status-badge current">Index {answer.index_version}</span>
        )}
      </header>

      <form className="agentic-chat-composer" onSubmit={handleSubmit}>
        <label className="knowledge-sr-only" htmlFor="grounded-qa-input">
          Ask a technical or regulatory question
        </label>
        <input
          id="grounded-qa-input"
          type="text"
          value={question}
          maxLength={500}
          placeholder="Ask about SOPs, restoration timelines, safety clearances, or tariff rules…"
          disabled={streaming}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <select
          aria-label="Filter by document type"
          value={docType}
          disabled={streaming}
          onChange={(e) => setDocType(e.target.value)}
        >
          <option value="">All types</option>
          <option value="SOP">SOP</option>
          <option value="STD">STD</option>
          <option value="GUIDE">GUIDE</option>
        </select>
        {streaming ? (
          <button
            type="button"
            className="knowledge-btn-secondary"
            onClick={() => abortRef.current?.abort()}
          >
            Cancel
          </button>
        ) : (
          <button
            type="submit"
            className="knowledge-btn-primary"
            disabled={question.trim().length < 3}
          >
            Ask (SSE)
          </button>
        )}
      </form>

      {error && <KnowledgeErrorBanner error={error} onRetry={() => void runQuery(question)} />}

      {streaming && (
        <div role="status" aria-live="polite">
          <KnowledgeLoadingSkeleton label={`Streaming verified answer (${stage || "retrieving"})…`} />
          {streamedText && <RichText className="knowledge-stream-preview" text={streamedText} />}
        </div>
      )}

      {!streaming && !answer && !error && (
        <KnowledgeEmptyState
          onPickExample={(sample: string) => {
            setQuestion(sample);
            void runQuery(sample);
          }}
        />
      )}

      {answer && (
        <article className="knowledge-answer-box" aria-live="polite">
          {answer.refused ? (
            <div className="knowledge-refusal-box" role="status">
              <strong>Refused — Insufficient Grounded Evidence</strong>
              <p className="knowledge-refusal-reason">
                {answer.reason || "No supporting passage was found in the current GridSense corpus."}
              </p>
              <RichText text={answer.answer} />
            </div>
          ) : (
            <>
              <RichText text={answer.answer} />
              {answer.citations.length > 0 && (
                <div className="knowledge-citations-bar" aria-label="Verified citations">
                  <span className="knowledge-eyebrow">Sources (click to inspect):</span>
                  <div className="knowledge-citation-chips">
                    {answer.citations.map((cit, idx) => (
                      <button
                        key={`${cit.document}-${cit.page}-${idx}`}
                        type="button"
                        className="knowledge-citation-chip"
                        onClick={() => setSelectedCitation(cit)}
                      >
                        {cit.document}
                        {cit.version ? ` v${cit.version}` : ""} · p. {cit.page}
                        {cit.status ? ` (${cit.status})` : ""}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}

          <div className="knowledge-feedback-row" role="group" aria-label="Answer feedback">
            <span>Was this answer helpful?</span>
            <button
              type="button"
              className="knowledge-btn-secondary"
              aria-pressed={feedback === "helpful"}
              disabled={feedback !== null}
              onClick={() => setFeedback("helpful")}
            >
              Helpful
            </button>
            <button
              type="button"
              className="knowledge-btn-secondary"
              aria-pressed={feedback === "not_helpful"}
              disabled={feedback !== null}
              onClick={() => setFeedback("not_helpful")}
            >
              Not helpful
            </button>
            {feedback && <span role="status">Feedback recorded ({feedback.replace("_", " ")}).</span>}
          </div>
        </article>
      )}

      <CitationDrawer citation={selectedCitation} onClose={() => setSelectedCitation(null)} />
    </section>
  );
}
