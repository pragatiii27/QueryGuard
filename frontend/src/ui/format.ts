export function formatNumber(value: number, digits = 2): string {
  return value.toLocaleString("en-US", { maximumFractionDigits: digits });
}

export function compactNumber(value: number): string {
  if (Math.abs(value) < 10_000) return formatNumber(value);
  return value.toLocaleString("en-US", { notation: "compact", maximumFractionDigits: 1 });
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "Not measured";
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

export function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** "total_revenue" -> "Total revenue" */
export function readable(name: string): string {
  const text = name.replaceAll("_", " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

const DAY = { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" } as const;

/** Dates come as UTC. Showing them in local time could move them to another day. */
export function formatCell(value: unknown, kind: string): string {
  if (value === null || value === undefined) return "";
  if (kind === "number" && typeof value === "number") return formatNumber(value);
  if (kind === "boolean") return value ? "Yes" : "No";
  if (kind === "date" && typeof value === "string") {
    return new Date(`${value}T00:00:00Z`).toLocaleDateString(undefined, DAY);
  }
  if (kind === "datetime" && typeof value === "string") {
    return value.replace("T", " ").replace("+00:00", "");
  }
  return String(value);
}
