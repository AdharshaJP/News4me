export function editionDateLine(iso: string): string {
  const d = new Date(`${iso}T12:00:00`);
  const weekday = d.toLocaleDateString("en-US", { weekday: "long" });
  const rest = d.toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
  return `${weekday} · ${rest}`;
}

export function timeAgo(iso: string, now = Date.now()): string {
  const mins = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.round(hrs / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

export function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

/** Shift an ISO date (YYYY-MM-DD) by whole days, timezone-safe. */
export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** "Printed 8:00 AM" / "Reprint 2:15 PM", in the reader's own timezone. */
export function versionLabel(kind: "printed" | "reprint", generatedAt: string): string {
  const time = new Date(generatedAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  return `${kind === "printed" ? "Printed" : "Reprint"} ${time}`;
}

const ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];

/** The volume (years since the paper began in 2026) and issue number (day of the year) printed above the title. A convention of the page design. */
export function editionNumber(iso: string): { volume: string; number: number } {
  const d = new Date(`${iso}T12:00:00Z`);
  const start = Date.UTC(d.getUTCFullYear(), 0, 0);
  const number = Math.floor((d.getTime() - start) / 86400000);
  const vol = Math.max(1, d.getUTCFullYear() - 2025);
  return { volume: ROMAN[vol] ?? String(vol), number };
}
