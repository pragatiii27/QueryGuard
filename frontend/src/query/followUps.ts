import type { QueryDetail } from "../api/types";

/** Follow-ups that make sense for this answer, judged by its shape. */
export function followUps(query: QueryDetail): string[] {
  const { chart, result } = query;
  if (!result?.rows.length || !chart) return [];
  const has = (kind: string) => query.sql_parts.some((part) => part.kind === kind);
  const x = result.columns.find((column) => column.name === chart.x);
  const isOverTime = x?.kind === "date" || x?.kind === "datetime";
  const found: string[] = [];
  if (chart.type === "kpi") found.push("Split this by month");
  else if (isOverTime) {
    const isQuarterly = /quarter/i.test(chart.x ?? "");
    found.push(isQuarterly ? "Show this per month" : "Show this per quarter");
    found.push("Add the change from the period before");
  } else if (has("group")) {
    found.push("Show each one's share of the total", "Split this by month");
  }
  if (!isOverTime && result.rows.length > 5) found.push("Only the top 5");
  return found;
}
