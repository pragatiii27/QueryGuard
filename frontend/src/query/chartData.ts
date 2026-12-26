import type { Cell, Chart, Column } from "../api/types";
import { formatCell, readable } from "../ui/format";

export type Point = { label: string; [series: string]: string | number | null };
export type Plot = { points: Point[]; series: { key: string; name: string }[] };

const MONTH = { month: "short", year: "numeric", timeZone: "UTC" } as const;

/** Month starts read better as "Jan 2026" than as "Jan 1, 2026". */
function axisLabels(values: Cell[], kind: Column["kind"]): string[] {
  const dates = values.map((value) => String(value).slice(0, 10));
  const isTime = kind === "date" || kind === "datetime";
  if (isTime && dates.every((date) => date.endsWith("-01"))) {
    return dates.map((date) => new Date(`${date}T00:00:00Z`).toLocaleDateString("en-US", MONTH));
  }
  if (isTime) return dates.map((date) => formatCell(date, "date"));
  return values.map((value) => (value === null ? "(empty)" : String(value)));
}

const toNumber = (cell: Cell | undefined) => (typeof cell === "number" ? cell : null);

/** Turn rows into points. Lines and time bars run from old to new. */
export function toPlot(chart: Chart, columns: Column[], rows: Cell[][]): Plot {
  const at = (name: string | null) => columns.findIndex((column) => column.name === name);
  const x = at(chart.x);
  const kind = columns[x]?.kind ?? "text";
  const isTimeline = chart.options.includes("line");
  const sorted = isTimeline
    ? [...rows].sort((a, b) => String(a[x]).localeCompare(String(b[x]), "en", { numeric: true }))
    : rows;

  // Keys are made up, so a column called "label" or "__proto__" cannot cause trouble.
  if (chart.series === null) {
    const series = chart.y.map((name, index) => ({ key: `s${index}`, name: readable(name) }));
    const labels = axisLabels(
      sorted.map((row) => row[x] ?? null),
      kind,
    );
    const points = sorted.map((row, index) => {
      const point: Point = { label: labels[index] ?? "" };
      chart.y.forEach((name, column) => {
        point[`s${column}`] = toNumber(row[at(name)]);
      });
      return point;
    });
    return { points, series };
  }

  const group = at(chart.series);
  const measure = at(chart.y[0] ?? null);
  // Sorted by name, so a group keeps its colour when the numbers change.
  const names = [...new Set(rows.map((row) => String(row[group])))].sort();
  const steps = [...new Set(sorted.map((row) => row[x] ?? null))];
  const labels = axisLabels(steps, kind);
  const points = steps.map((step, index) => {
    const point: Point = { label: labels[index] ?? "" };
    names.forEach((name, column) => {
      const row = rows.find((r) => r[x] === step && String(r[group]) === name);
      point[`s${column}`] = toNumber(row?.[measure]);
    });
    return point;
  });
  return { points, series: names.map((name, index) => ({ key: `s${index}`, name })) };
}
