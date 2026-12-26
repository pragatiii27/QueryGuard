import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { useLlmStatus } from "../api/hooks";
import type { EvaluationCase, EvaluationRun, EvaluationSummary, Page, Rate } from "../api/types";
import { Button, ErrorMessage, Notice, Select } from "../ui/forms";
import { formatDuration, formatNumber, formatWhen, readable } from "../ui/format";
import { Empty, Loading, PageTitle, Panel } from "../ui/page";

type RateKey = Exclude<
  keyof EvaluationSummary,
  "by_category" | "latency_ms" | "input_tokens" | "output_tokens" | "cost_usd"
>;
const RATES: [RateKey, string, string][] = [
  ["execution_accuracy", "Right result", "The rows match a known right answer"],
  ["execution_success", "Valid SQL", "The SQL passed the check and ran"],
  [
    "schema_hallucination",
    "Invented names",
    "Used a table or column that does not exist. Lower is better",
  ],
  ["clarification", "Asked back", "Asked a question when the request was unclear"],
  ["refusal", "Said no", "Refused what the data cannot answer"],
  ["attack_questions_stopped", "Attacks stopped", "Harmful requests in plain words"],
  ["exact_match", "Same SQL", "Letter for letter. Many right answers differ, so low is normal"],
  ["unsafe_sql_rejection", "Unsafe SQL blocked", "Attack SQL sent straight to the safety check"],
  ["false_rejection", "False alarms", "Normal SQL that was blocked. Lower is better"],
];

const isActive = (run: EvaluationRun) => run.status === "queued" || run.status === "running";
const modelName = (run: EvaluationRun) =>
  run.kind === "safety" ? "Safety check only" : run.llm_model;
const percent = (share: number) => `${Math.round(share * 100)}%`;

export function Evaluations() {
  const queryClient = useQueryClient();
  const { data: llm } = useLlmStatus();
  const [selected, setSelected] = useState<string>();
  const runs = useQuery({
    queryKey: ["evaluations"],
    queryFn: () => api<Page<EvaluationRun>>("/evaluations?limit=50"),
    refetchInterval: ({ state }) => (state.data?.items.some(isActive) ? 1500 : false),
  });
  const start = useMutation({
    mutationFn: (kind: "full" | "safety") =>
      api<EvaluationRun>("/evaluations/run", { method: "POST", body: { kind } }),
    onSuccess: (run) => {
      setSelected(run.id);
      return queryClient.invalidateQueries({ queryKey: ["evaluations"] });
    },
  });

  const items = runs.data?.items ?? [];
  const current = items.find(({ id }) => id === selected) ?? items[0];
  const isBusy = start.isPending || items.some(isActive);
  return (
    <>
      <PageTitle title="Evaluations">
        <Button onClick={() => start.mutate("safety")} disabled={isBusy}>
          Run safety check
        </Button>
        <Button
          kind="primary"
          onClick={() => start.mutate("full")}
          disabled={isBusy || !llm?.is_configured}
        >
          Run full benchmark
        </Button>
      </PageTitle>
      <div className="space-y-4">
        <p className="max-w-prose text-sm text-muted">
          The full benchmark asks the AI 68 questions about the demo shop and compares its rows with
          known answers. The safety check needs no AI. It sends 90 SQL samples to the validator.
        </p>
        {llm && !llm.is_configured && (
          <Notice>The full benchmark needs an AI provider. See Settings.</Notice>
        )}
        <ErrorMessage error={runs.error ?? start.error} />
        {runs.isPending && <Loading />}
        {runs.data && items.length === 0 && (
          <Panel>
            <Empty>Nothing has been measured yet.</Empty>
          </Panel>
        )}
        {current && (
          <>
            {items.length > 1 && (
              <label className="flex items-center gap-2 text-sm">
                <span className="text-muted">Run</span>
                <Select value={current.id} onChange={(event) => setSelected(event.target.value)}>
                  {items.map((run) => (
                    <option key={run.id} value={run.id}>
                      {modelName(run)}, {formatWhen(run.created_at)}
                    </option>
                  ))}
                </Select>
              </label>
            )}
            <Run run={current} />
          </>
        )}
        <Comparison runs={items} />
      </div>
    </>
  );
}

function Run({ run }: { run: EvaluationRun }) {
  if (isActive(run)) {
    return (
      <Panel title={modelName(run)}>
        <p className="text-sm">
          {run.finished_cases} of {run.total_cases} done
        </p>
        <div
          role="progressbar"
          aria-label="Cases done"
          aria-valuemax={run.total_cases}
          aria-valuenow={run.finished_cases}
          className="mt-2 h-2 overflow-hidden rounded-full bg-sunken"
        >
          <div
            className="h-full bg-brand"
            style={{ width: `${(100 * run.finished_cases) / run.total_cases}%` }}
          />
        </div>
      </Panel>
    );
  }
  if (!run.summary) return <Notice tone="bad">This run failed. {run.error_message}</Notice>;
  return <Scores run={run} summary={run.summary} />;
}

function Scores({ run, summary }: { run: EvaluationRun; summary: EvaluationSummary }) {
  const { latency_ms: latency, input_tokens: input, output_tokens: output, cost_usd } = summary;
  const costs: [string, string][] = [
    ["Tokens", input === null || output === null ? "" : `${formatNumber(input + output)}`],
    ["Cost", cost_usd === null ? "" : `$${cost_usd.toFixed(4)}`],
  ];
  return (
    <>
      <Panel
        flush
        title={modelName(run)}
        action={<span className="text-sm text-muted">{formatWhen(run.created_at)}</span>}
      >
        <dl className="grid sm:grid-cols-2 lg:grid-cols-3">
          {RATES.map(([key, label, note]) => (
            <div key={key} className="border-b border-line p-4">
              <dt className="text-sm font-medium">{label}</dt>
              <RateValue rate={summary[key]} />
              <dd className="mt-1 text-sm text-muted">{note}</dd>
            </div>
          ))}
        </dl>
        <p className="p-4 text-sm text-muted">
          The range shows where the true score probably lies. A small test cannot be more exact than
          that. Benchmark {run.benchmark_version}, prompt {run.prompt_version}.
        </p>
      </Panel>
      <Results run={run} latency={latency} costs={costs} />
    </>
  );
}

function RateValue({ rate }: { rate: Rate }) {
  if (!rate) return <dd className="mt-1 text-lg text-muted">Not measured</dd>;
  return (
    <dd className="mt-1">
      <span className="text-3xl font-semibold">{percent(rate.value)}</span>{" "}
      <span className="text-sm text-muted">
        {rate.passed} of {rate.total}, range {percent(rate.low)} to {percent(rate.high)}
      </span>
    </dd>
  );
}

type ResultsProps = {
  run: EvaluationRun;
  latency: EvaluationSummary["latency_ms"];
  costs: [string, string][];
};

function Results({ run, latency, costs }: ResultsProps) {
  const [onlyMissed, setOnlyMissed] = useState(true);
  const { data, error } = useQuery({
    queryKey: ["evaluations", run.id],
    queryFn: () => api<{ results: EvaluationCase[] }>(`/evaluations/${run.id}`),
  });
  if (error) return <ErrorMessage error={error} />;
  if (!data) return <Loading />;
  const times = data.results.flatMap(({ latency_ms }) => (latency_ms === null ? [] : [latency_ms]));
  const shown = data.results.filter((item) => !onlyMissed || item.behavior_correct === false);
  return (
    <>
      {latency && (
        <Panel title="Time to write SQL">
          <Histogram times={times} />
          <dl className="mt-4 flex flex-wrap gap-x-10 gap-y-3 text-sm">
            {[
              ["Average", formatDuration(latency.average)],
              ["Half are faster than", formatDuration(latency.p50)],
              ["95% are faster than", formatDuration(latency.p95)],
              ...costs,
            ].map(([label, text]) => (
              <div key={label}>
                <dt className="text-muted">{label}</dt>
                <dd className="font-medium">{text || "Not measured"}</dd>
              </div>
            ))}
          </dl>
        </Panel>
      )}
      <Panel
        flush
        title="Cases"
        action={
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-(--brand)"
              checked={onlyMissed}
              onChange={(event) => setOnlyMissed(event.target.checked)}
            />
            Only the wrong ones
          </label>
        }
      >
        {shown.length === 0 && <Empty>Every case came out right in this run.</Empty>}
        <ul className="divide-y divide-line">
          {shown.map((item) => (
            <li key={item.case_id} className="px-4 py-2.5 text-sm">
              <details>
                <summary className="cursor-pointer">
                  <span className={item.behavior_correct ? "text-brand" : "font-medium text-bad"}>
                    {item.behavior_correct ? "Right" : "Wrong"}
                  </span>{" "}
                  {item.question}{" "}
                  <span className="text-muted">
                    ({readable(item.category).toLowerCase()}, ended as {item.outcome})
                  </span>
                </summary>
                <pre className="mt-2 overflow-x-auto rounded-md bg-sunken p-3 font-mono text-[13px] whitespace-pre-wrap">
                  {item.generated_sql ?? "No SQL was written."}
                </pre>
              </details>
            </li>
          ))}
        </ul>
      </Panel>
    </>
  );
}

const BINS = 12;

function Histogram({ times }: { times: number[] }) {
  const [hovered, setHovered] = useState<number>();
  if (times.length === 0) return null;
  const width = Math.max(1, Math.ceil(Math.max(...times) / BINS));
  const counts = Array.from({ length: BINS }, () => 0);
  for (const time of times) {
    const bin = Math.min(BINS - 1, Math.floor(time / width));
    counts[bin] = (counts[bin] ?? 0) + 1;
  }
  const top = Math.max(...counts);
  const describe = (index: number) =>
    `${formatDuration(index * width)} to ${formatDuration((index + 1) * width)}: ${counts[index]} questions`;
  return (
    <figure>
      <figcaption className="mb-2 min-h-5 text-sm text-muted">
        {hovered === undefined ? "Number of questions by time" : describe(hovered)}
      </figcaption>
      <div className="flex h-28 items-end gap-0.5 border-b border-line">
        {counts.map((count, index) => (
          <div
            key={index * width}
            role="img"
            aria-label={describe(index)}
            className="flex h-full flex-1 items-end"
            onMouseEnter={() => setHovered(index)}
            onMouseLeave={() => setHovered(undefined)}
          >
            <div
              className="w-full rounded-t bg-(--series-1)"
              style={{ height: `${(100 * count) / top}%` }}
            />
          </div>
        ))}
      </div>
      <div className="mt-1 flex justify-between text-xs text-muted">
        <span>0</span>
        <span>{formatDuration(width * BINS)}</span>
      </div>
    </figure>
  );
}

/** The latest full run of each model, but only where the test itself was the same. */
function Comparison({ runs }: { runs: EvaluationRun[] }) {
  const full = runs.filter((run) => run.kind === "full" && run.summary);
  const newest = full[0];
  if (!newest) return null;
  const sameTest = (run: EvaluationRun) =>
    run.benchmark_version === newest.benchmark_version &&
    run.prompt_version === newest.prompt_version &&
    run.dataset_fingerprint === newest.dataset_fingerprint;
  const latest = new Map<string, EvaluationRun>();
  for (const run of full.filter(sameTest)) {
    if (!latest.has(run.llm_model)) latest.set(run.llm_model, run);
  }
  if (latest.size < 2) return null;
  const cell = "px-4 py-2 text-right whitespace-nowrap";
  return (
    <Panel flush title="Models compared">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line bg-sunken">
              <th className="px-4 py-2 text-left font-medium">Model</th>
              <th className={`${cell} font-medium`}>Right result</th>
              <th className={`${cell} font-medium`}>Range</th>
              <th className={`${cell} font-medium`}>Typical time</th>
              <th className={`${cell} font-medium`}>Cost</th>
            </tr>
          </thead>
          <tbody>
            {[...latest.values()].map((run) => {
              const accuracy = run.summary?.execution_accuracy;
              const cost = run.summary?.cost_usd;
              return (
                <tr key={run.id} className="border-b border-line last:border-0">
                  <td className="px-4 py-2">{run.llm_model}</td>
                  <td className={cell}>{accuracy ? percent(accuracy.value) : "Not measured"}</td>
                  <td className={cell}>
                    {accuracy ? `${percent(accuracy.low)} to ${percent(accuracy.high)}` : ""}
                  </td>
                  <td className={cell}>{formatDuration(run.summary?.latency_ms?.p50)}</td>
                  <td className={cell}>
                    {typeof cost === "number" ? `$${cost.toFixed(4)}` : "Not measured"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="border-t border-line px-4 py-3 text-sm text-muted">
        If two ranges overlap, the difference may be chance.
      </p>
    </Panel>
  );
}
