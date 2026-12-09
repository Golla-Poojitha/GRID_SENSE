/**
 * Canonical presentation-boundary formatter for GridSense.
 * All backend timestamps are UTC ISO-8601; convert to Asia/Kolkata here only.
 */
const IST_DATE_TIME = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  year: "numeric",
  month: "short",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

const IST_DATE = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  year: "numeric",
  month: "short",
  day: "2-digit",
});

export function formatIstDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return `${IST_DATE_TIME.format(dt)} IST`;
}

export function formatIstDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return IST_DATE.format(dt);
}

export function formatLabel(value: string | null | undefined, fallback = "—"): string {
  if (!value) return fallback;
  return value
    .replace(/[:_-]+/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

export function formatStatus(value: string | null | undefined, fallback = "—"): string {
  if (!value) return fallback;
  const spaced = value.replace(/[_-]+/g, " ").trim();
  return spaced ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : fallback;
}
