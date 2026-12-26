import type { ReactElement } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell as Slice,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Cell, Chart, ChartType, Column } from "../api/types";
import { compactNumber, formatNumber, readable } from "../ui/format";
import { type Plot, toPlot } from "./chartData";

const colour = (index: number) => `var(--series-${index + 1})`;
/** Colour tells series apart. A single series needs none, so it is silver. */
const seriesColour = (plot: Plot, index: number) =>
  plot.series.length > 1 ? colour(index) : "var(--series-solo)";
const isAnimated = () =>
  globalThis.matchMedia?.("(prefers-reduced-motion: no-preference)").matches === true;
const TICK = { fill: "var(--muted)", fontSize: 12 };
const AXIS = { stroke: "var(--line)", tickLine: false, tick: TICK };
const GRID = { stroke: "var(--chart-grid)" };
const LONGEST_LABEL = 30;

const shorten = (text: string) =>
  text.length > LONGEST_LABEL ? `${text.slice(0, LONGEST_LABEL - 1)}…` : text;

const tooltip = (
  <Tooltip
    formatter={(value) => formatNumber(Number(value))}
    cursor={{ fill: "var(--sunken)", stroke: "var(--line)" }}
    contentStyle={{
      background: "var(--surface)",
      border: "1px solid var(--line)",
      borderRadius: 6,
      fontSize: 13,
    }}
    labelStyle={{ color: "var(--ink)", fontWeight: 500 }}
    itemStyle={{ color: "var(--ink)" }}
  />
);

const legendText = (name: string) => <span style={{ color: "var(--muted)" }}>{name}</span>;
const legendFor = (plot: Plot) =>
  plot.series.length > 1 ? <Legend formatter={legendText} iconSize={10} /> : null;

type Props = { chart: Chart; type: ChartType; columns: Column[]; rows: Cell[][] };

export default function ResultChart({ chart, type, columns, rows }: Props) {
  if (type === "kpi") return <Figures chart={chart} columns={columns} row={rows[0] ?? []} />;
  const plot = toPlot(chart, columns, rows);
  const isHorizontal = type === "bar" && !chart.options.includes("line");
  const height = isHorizontal ? Math.max(180, plot.points.length * 34 + 50) : 380;
  const measures = chart.y.map(readable).join(", ");
  const split = chart.series ? `, per ${readable(chart.series).toLowerCase()}` : "";
  return (
    <figure className="p-4">
      <figcaption className="mb-3 text-sm text-muted">
        {measures} by {readable(chart.x ?? "").toLowerCase()}
        {split}
      </figcaption>
      <ResponsiveContainer width="100%" height={height}>
        {draw(type, plot, isHorizontal)}
      </ResponsiveContainer>
    </figure>
  );
}

function draw(type: ChartType, plot: Plot, isHorizontal: boolean): ReactElement {
  const margin = { top: 8, right: 24, bottom: 4, left: 4 };
  const xAxis = <XAxis dataKey="label" {...AXIS} minTickGap={24} />;
  const yAxis = <YAxis {...AXIS} axisLine={false} tickFormatter={compactNumber} width={56} />;
  const grid = <CartesianGrid {...GRID} vertical={false} />;

  if (type === "line") {
    return (
      <LineChart data={plot.points} margin={margin}>
        {grid}
        {xAxis}
        {yAxis}
        {tooltip}
        {legendFor(plot)}
        {plot.series.map(({ key, name }, index) => (
          <Line
            key={key}
            dataKey={key}
            name={name}
            stroke={seriesColour(plot, index)}
            strokeWidth={2}
            dot={plot.points.length <= 24 ? { r: 3, fill: seriesColour(plot, index) } : false}
            activeDot={{ r: 5, stroke: "var(--surface)", strokeWidth: 2 }}
            isAnimationActive={isAnimated()}
            animationDuration={500}
          />
        ))}
      </LineChart>
    );
  }
  if (type === "area") {
    return (
      <AreaChart data={plot.points} margin={margin}>
        {grid}
        {xAxis}
        {yAxis}
        {tooltip}
        <Area
          dataKey="s0"
          name={plot.series[0]?.name}
          stroke={seriesColour(plot, 0)}
          strokeWidth={2}
          fill={seriesColour(plot, 0)}
          fillOpacity={0.12}
          isAnimationActive={isAnimated()}
          animationDuration={500}
        />
      </AreaChart>
    );
  }
  if (type === "pie") {
    const slices = plot.points.map((point) => ({ name: point.label, value: point.s0 }));
    const total = slices.reduce((sum, slice) => sum + Number(slice.value), 0);
    return (
      <PieChart>
        <Pie
          data={slices}
          dataKey="value"
          nameKey="name"
          outerRadius={110}
          stroke="var(--surface)"
          strokeWidth={2}
          isAnimationActive={isAnimated()}
          animationDuration={500}
          label={({ x, y, textAnchor, value }) => (
            <text x={x} y={y} textAnchor={textAnchor} fill="var(--ink)" fontSize={12} dy={4}>
              {formatNumber((100 * Number(value)) / total, 1)}%
            </text>
          )}
        >
          {slices.map((slice, index) => (
            <Slice key={slice.name} fill={colour(index)} />
          ))}
        </Pie>
        {tooltip}
        <Legend formatter={legendText} iconSize={10} />
      </PieChart>
    );
  }
  const bars = plot.series.map(({ key, name }, index) => (
    <Bar
      key={key}
      dataKey={key}
      name={name}
      fill={seriesColour(plot, index)}
      maxBarSize={24}
      radius={isHorizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]}
      isAnimationActive={isAnimated()}
      animationDuration={500}
      label={
        isHorizontal && plot.series.length === 1
          ? {
              position: "right",
              fill: "var(--muted)",
              fontSize: 12,
              formatter: (value) => compactNumber(Number(value)),
            }
          : false
      }
    />
  ));
  if (isHorizontal) {
    return (
      <BarChart data={plot.points} layout="vertical" margin={{ ...margin, right: 64 }}>
        <CartesianGrid {...GRID} horizontal={false} />
        <XAxis type="number" {...AXIS} axisLine={false} tickFormatter={compactNumber} />
        <YAxis type="category" dataKey="label" {...AXIS} width={150} tickFormatter={shorten} />
        {tooltip}
        {legendFor(plot)}
        {bars}
      </BarChart>
    );
  }
  return (
    <BarChart data={plot.points} margin={margin}>
      {grid}
      {xAxis}
      {yAxis}
      {tooltip}
      {legendFor(plot)}
      {bars}
    </BarChart>
  );
}

function Figures({ chart, columns, row }: { chart: Chart; columns: Column[]; row: Cell[] }) {
  return (
    <dl className="flex flex-wrap gap-x-12 gap-y-4 p-4">
      {chart.y.map((name) => {
        const cell = row[columns.findIndex((column) => column.name === name)];
        return (
          <div key={name}>
            <dt className="text-sm text-muted">{readable(name)}</dt>
            <dd className="mt-1 text-6xl font-semibold tracking-tight">
              {typeof cell === "number" ? formatNumber(cell) : (cell ?? "empty")}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}
