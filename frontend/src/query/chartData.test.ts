import type { Chart, Column } from "../api/types";
import { toPlot } from "./chartData";

const column = (name: string, kind: Column["kind"]): Column => ({ name, kind });
const line = (y: string[], series: string | null = null): Chart => ({
  type: "line",
  options: ["line"],
  x: "month",
  y,
  series,
});

test("months are sorted and labelled without shifting by a time zone", () => {
  const plot = toPlot(
    line(["revenue"]),
    [column("month", "date"), column("revenue", "number")],
    [
      ["2026-02-01", 5],
      ["2026-01-01", 3],
    ],
  );
  expect(plot.points).toEqual([
    { label: "Jan 2026", s0: 3 },
    { label: "Feb 2026", s0: 5 },
  ]);
  expect(plot.series).toEqual([{ key: "s0", name: "Revenue" }]);
});

test("numbers used as time are sorted as numbers", () => {
  const plot = toPlot(
    line(["n"]),
    [column("month", "number"), column("n", "number")],
    [
      [10, 1],
      [2, 1],
    ],
  );
  expect(plot.points.map((point) => point.label)).toEqual(["2", "10"]);
});

test("groups become lines, and a missing value is a gap, not zero", () => {
  const plot = toPlot(
    line(["n"], "segment"),
    [column("month", "date"), column("segment", "text"), column("n", "number")],
    [
      ["2026-01-01", "b", 1],
      ["2026-01-01", "a", 2],
      ["2026-02-01", "a", 3],
    ],
  );
  expect(plot.series.map((series) => series.name)).toEqual(["a", "b"]);
  expect(plot.points[1]).toEqual({ label: "Feb 2026", s0: 3, s1: null });
});
