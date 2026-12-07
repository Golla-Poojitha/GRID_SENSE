type ReasonChipsProps = { reasons: string[] };

export default function ReasonChips({ reasons }: ReasonChipsProps) {
  if (reasons.length === 0) return <span className="muted">No reason recorded</span>;
  return <ul className="reason-chips" aria-label="Reasons">
    {reasons.map((reason, index) => <li className="reason-chip" key={`${reason}-${index}`}>{reason}</li>)}
  </ul>;
}
