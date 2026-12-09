import { useState } from "react";
import { useSubmitFeedback } from "./api";
import { formatDate, formatTime } from "./format";
import { ApiState } from "./StateViews";
import type { FeedbackIn, FeedbackOutcome, FeedbackRecord } from "./types";

const options: Array<{ outcome: FeedbackOutcome; label: string }> = [
  { outcome: "confirmed", label: "Confirmed" },
  { outcome: "false_positive", label: "False positive" },
  { outcome: "no_issue", label: "No issue" },
  { outcome: "access_denied", label: "Access denied" },
];

function outcomeLabel(outcome: FeedbackOutcome): string {
  return options.find((item) => item.outcome === outcome)?.label ?? outcome.replace(/_/g, " ");
}

function signedInInspector(): string {
  try {
    const token = window.sessionStorage.getItem("gridsense.access_token");
    const payload = token?.split(".")[1];
    if (!payload) return "";
    const base64 = payload.replace(/-/g, "+").replace(/_/g, "/");
    const decoded: unknown = JSON.parse(window.atob(base64.padEnd(Math.ceil(base64.length / 4) * 4, "=")));
    if (decoded && typeof decoded === "object" && "sub" in decoded && typeof decoded.sub === "string") {
      return decoded.sub;
    }
    return "";
  } catch {
    return "";
  }
}

export default function FeedbackButtons({
  meterId,
  feedbackHistory = [],
}: {
  meterId: string;
  feedbackHistory?: FeedbackRecord[];
}) {
  const [inspector, setInspector] = useState<string>(() => signedInInspector());
  const [notes, setNotes] = useState("");
  const [pendingOutcome, setPendingOutcome] = useState<FeedbackOutcome | null>(null);
  const mutation = useSubmitFeedback();

  function submit() {
    if (!pendingOutcome || !inspector.trim()) return;
    const body: FeedbackIn = { outcome: pendingOutcome, inspector: inspector.trim() };
    if (notes.trim()) body.notes = notes.trim();
    mutation.mutate({ meterId, body }, {
      onSuccess: () => {
        setPendingOutcome(null);
        setNotes("");
      },
    });
  }

  return <section className="feedback-section" aria-labelledby="feedback-title">
    <h3 id="feedback-title">Inspection feedback</h3>
    <div className="feedback-fields">
      <label>Inspector <input value={inspector} maxLength={50} required onChange={(event) => setInspector(event.target.value)} placeholder="Your name" /></label>
      <label>Notes (optional) <textarea value={notes} maxLength={500} rows={2} onChange={(event) => setNotes(event.target.value)} placeholder="Add a short note" /></label>
    </div>
    <div className="feedback-actions">
      {options.map(({ outcome, label }) => <button key={outcome} type="button" disabled={mutation.isPending || !inspector.trim()}
        onClick={() => { mutation.reset(); setPendingOutcome(outcome); }}>{label}</button>)}
    </div>
    {pendingOutcome && <div className="confirm-box" role="alertdialog" aria-labelledby="confirm-title" aria-describedby="confirm-description">
      <h4 id="confirm-title">Confirm inspection outcome</h4>
      <p id="confirm-description">Record {pendingOutcome.replace(/_/g, " ").toUpperCase()} for {meterId}? This saves one inspection label.</p>
      <div className="feedback-actions">
        <button type="button" className="primary-button" disabled={mutation.isPending || !inspector.trim()} onClick={submit}>
          {mutation.isPending ? "Saving…" : "Yes, record"}
        </button>
        <button type="button" disabled={mutation.isPending} onClick={() => setPendingOutcome(null)}>Cancel</button>
      </div>
    </div>}
    {mutation.isSuccess && <p className="success-message" role="status">
      {mutation.data.status === "already_recorded" ? "Already recorded" : `Saved (${mutation.data.inspection_id})`}
    </p>}
    {mutation.isError && <ApiState error={mutation.error} />}
    {feedbackHistory.length > 0 && <div className="feedback-history" aria-label="Recorded inspection feedback">
      <h4>Recorded feedback</h4>
      <ul>
        {feedbackHistory.map((entry) => <li key={entry.inspection_id}>
          <strong>{outcomeLabel(entry.outcome)}</strong> · {entry.inspector} ·{" "}
          <span>{entry.created_at ? formatTime(entry.created_at) : formatDate(entry.inspected_on)}</span>
          {entry.notes && <p>{entry.notes}</p>}
        </li>)}
      </ul>
    </div>}
  </section>;
}
