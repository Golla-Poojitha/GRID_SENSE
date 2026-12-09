import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../../api/client";
import { formatIstDateTime } from "../../shared/format";
import { RichText } from "../../shared/RichText";
import { deleteChatHistory, fetchChatHistory, sendChatMessage } from "./api";
import type { ChatMessage } from "./types";

function sourceLabel(source: string): string {
  if (source === "groq") return "Groq assistant";
  if (source === "knowledge" || source === "knowledge_fallback") return "GridSense knowledge base";
  if (source.startsWith("skill:")) return source.slice("skill:".length).replace(/_/g, " ");
  if (source === "guardrail") return "Safety guardrail";
  return "Assistant";
}

export function AgenticChat({ canAsk, activeSkills }: { canAsk: boolean; activeSkills: string[] }) {
  const client = useQueryClient();
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState("");
  const history = useQuery({ queryKey: ["knowledge", "chat", "history"], queryFn: fetchChatHistory, retry: false });

  async function submit(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (!canAsk || text.length < 2 || busy) return;
    setBusy(true); setError("");
    try {
      await client.cancelQueries({ queryKey: ["knowledge", "chat", "history"] });
      const exchange = await sendChatMessage(text, activeSkills);
      client.setQueryData<{ messages: ChatMessage[] }>(["knowledge", "chat", "history"], (current) => ({
        messages: [...(current?.messages ?? []), ...exchange.messages],
      }));
      setDraft("");
    } catch (cause) {
      setError((cause as ApiError)?.message ?? "The assistant could not complete that reply.");
    } finally { setBusy(false); }
  }

  async function clearHistory() {
    setBusy(true); setError("");
    try {
      await client.cancelQueries({ queryKey: ["knowledge", "chat", "history"] });
      await deleteChatHistory();
      client.setQueryData<{ messages: ChatMessage[] }>(["knowledge", "chat", "history"], { messages: [] });
      setConfirmDelete(false);
    } catch (cause) {
      setError((cause as ApiError)?.message ?? "Chat history could not be deleted.");
    } finally { setBusy(false); }
  }

  const messages = history.data?.messages ?? [];

  useEffect(() => {
    if (typeof messagesEndRef.current?.scrollIntoView === "function") {
      messagesEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages.length, busy]);

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!busy && !history.isLoading && draft.trim().length >= 2) {
        void submit(event as unknown as FormEvent);
      }
    }
  }
  return <section className="knowledge-card agentic-chat" aria-label="Agentic chat">
    <header className="knowledge-card-header">
      <div><h2>GridSense chat</h2><p>General questions use Groq when configured. GridSense answers and skill actions use authenticated APIs and stored knowledge.</p></div>
      {confirmDelete ? <div className="knowledge-confirm-actions" role="alertdialog" aria-label="Delete chat history">
        <span>Delete your saved chat?</span>
        <button type="button" className="knowledge-btn-primary" disabled={busy} onClick={() => void clearHistory()}>Delete</button>
        <button type="button" className="knowledge-btn-secondary" disabled={busy} onClick={() => setConfirmDelete(false)}>Cancel</button>
      </div> : <button type="button" className="knowledge-btn-secondary" disabled={busy || messages.length === 0}
        onClick={() => setConfirmDelete(true)}>Delete my chat</button>}
    </header>
    {history.isLoading && <p className="knowledge-muted">Loading your saved conversation…</p>}
    {history.error && <p className="knowledge-refusal-reason" role="alert">Could not load chat history: {(history.error as ApiError).message}</p>}
    <div className="agentic-chat-messages" aria-live="polite" aria-label="Conversation">
      {messages.length === 0 && !history.isLoading && <p className="knowledge-muted">Your conversation will appear here and be saved to your account.</p>}
      {messages.map((message) => <article key={message.id} className={`agentic-chat-message ${message.role}`}>
        <div className="agentic-chat-message-meta"><strong>{message.role === "user" ? "You" : "GridSense assistant"}</strong>
          <span>{message.role === "assistant" ? sourceLabel(message.source) : formatIstDateTime(message.created_at)}</span>
        </div>
        <RichText text={message.content} />
      </article>)}
      {busy && <div className="agentic-chat-message assistant" role="status"><strong>GridSense assistant</strong><p>Thinking…</p></div>}
      <div ref={messagesEndRef} />
    </div>
    {canAsk ? <form className="agentic-chat-composer" onSubmit={(event) => void submit(event)}>
      <label className="knowledge-sr-only" htmlFor="agentic-chat-input">Message GridSense assistant</label>
      <textarea id="agentic-chat-input" value={draft} maxLength={2000} rows={2}
        placeholder="Ask a general question or ask about GridSense… (Enter to send, Shift+Enter for new line)" disabled={busy || history.isLoading}
        onKeyDown={handleComposerKeyDown} onChange={(event) => setDraft(event.target.value)} />
      <button type="submit" className="knowledge-btn-primary" disabled={busy || history.isLoading || draft.trim().length < 2}>{busy ? "Sending…" : "Send"}</button>
    </form> : <p className="knowledge-muted">Activate a permitted skill above to ask questions with its live GridSense context.</p>}
    {error && <p className="knowledge-refusal-reason" role="alert">{error}</p>}
  </section>;
}
