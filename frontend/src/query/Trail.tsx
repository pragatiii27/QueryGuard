import { Check, ChevronDown, LoaderCircle, Minus, X } from "lucide-react";
import { type ReactNode, useState } from "react";
import type { QueryDetail, QueryStatus } from "../api/types";
import { formatDuration, formatNumber, formatWhen } from "../ui/format";
import { SqlBlock } from "./SqlBlock";

type State = "done" | "active" | "stopped" | "waiting" | "skipped";
type Step = { name: string; state: State; note: string };

const ORDER: QueryStatus[] = ["generating", "validating", "executing", "explaining"];

/** What really happened to this question, step by step. */
export function trailSteps(query: QueryDetail): Step[] {
  const usedSavedSql = query.origin === "rerun" || query.origin === "saved";
  const position = ORDER.indexOf(query.status);
  const isFinal = position === -1 && query.status !== "queued";

  const state = (index: number, isDone: boolean, isStopped: boolean): State => {
    if (isStopped) return "stopped";
    if (isDone) return "done";
    if (position === index) return "active";
    return isFinal ? "skipped" : "waiting";
  };

  const passed = query.validation_status === "passed";
  const blocked = query.validation_status === "rejected" && query.status === "rejected";
  const ran = query.row_count !== null;
  const hasSql = query.generated_sql !== null;
  const asked = query.status === "needs_clarification" || query.status === "cannot_answer";
  const write: Step = usedSavedSql
    ? { name: "Write SQL", state: "skipped", note: "Used the saved SQL" }
    : {
        name: "Write SQL",
        state:
          position === 0
            ? "active"
            : state(0, hasSql || asked, query.status === "failed" && !hasSql),
        note: query.generation_ms === null ? "" : formatDuration(query.generation_ms),
      };
  return [
    write,
    {
      name: "Safety check",
      state: position === 1 ? "active" : state(1, passed, blocked),
      note: blocked ? "Blocked" : passed ? "Passed" : "",
    },
    {
      name: "Run query",
      state: state(2, ran, query.status === "failed" && passed && !ran),
      note: ran ? formatDuration(query.execution_ms) : "",
    },
    {
      name: "Explain",
      state: state(3, query.answer !== null, false),
      note: query.answer ? (query.answer.source === "ai" ? "By AI" : "Computed") : "",
    },
  ];
}

const ICONS = { done: Check, stopped: X, active: LoaderCircle, waiting: Minus, skipped: Minus };
const LOOK: Record<State, string> = {
  done: "bg-brand text-brand-ink",
  active: "border border-brand text-brand",
  stopped: "bg-bad-wash text-bad",
  waiting: "border border-line text-muted",
  skipped: "border border-line text-muted",
};
const WORDS: Record<State, string> = {
  done: "done",
  active: "in progress",
  stopped: "stopped here",
  waiting: "not started",
  skipped: "not needed",
};

/** The four gates every question goes through. A gate that did something opens to show what. */
export function Trail({ query }: { query: QueryDetail }) {
  const [open, setOpen] = useState<number>();
  const steps = trailSteps(query);
  const details = open === undefined ? null : gateDetails(query, open);
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-surface">
      <ol
        aria-label="Progress"
        className="grid max-md:divide-y max-md:divide-line md:grid-cols-4 md:divide-x md:divide-line"
      >
        {steps.map((step, index) => {
          const Icon = ICONS[step.state];
          const isOpen = open === index;
          return (
            <li key={step.name}>
              <button
                type="button"
                aria-expanded={isOpen}
                aria-controls="gate-details"
                disabled={!gateDetails(query, index)}
                onClick={() => setOpen(isOpen ? undefined : index)}
                className={`relative flex w-full items-center gap-3 px-4 py-4 text-left transition-colors enabled:hover:bg-sunken disabled:cursor-default ${isOpen ? "bg-sunken" : ""}`}
              >
                <span aria-hidden className="absolute inset-x-0 top-0 h-0.5 overflow-hidden">
                  {step.state === "active" && (
                    <span className="block h-full w-2/5 animate-scan bg-brand" />
                  )}
                  {step.state === "done" && <span className="block h-full bg-brand" />}
                  {step.state === "stopped" && <span className="block h-full bg-bad" />}
                </span>
                <span
                  className={`grid size-8 shrink-0 place-items-center rounded-full ${LOOK[step.state]}`}
                >
                  <Icon
                    size={16}
                    aria-hidden
                    className={step.state === "active" ? "animate-spin" : ""}
                  />
                </span>
                <span className="min-w-0 flex-1">
                  <span className={step.state === "waiting" ? "text-muted" : "font-medium"}>
                    {step.name}
                  </span>
                  <span className="sr-only">, {WORDS[step.state]}</span>
                  <span className="block min-h-5 truncate text-sm text-muted">{step.note}</span>
                </span>
                {gateDetails(query, index) && (
                  <ChevronDown
                    size={16}
                    aria-hidden
                    className={`text-muted transition-transform ${isOpen ? "rotate-180" : ""}`}
                  />
                )}
              </button>
            </li>
          );
        })}
      </ol>
      <div id="gate-details">
        {details && (
          <div key={open} className="animate-open border-t border-line p-5">
            {details}
          </div>
        )}
      </div>
    </div>
  );
}

/** What one gate did. null while it has done nothing. */
function gateDetails(query: QueryDetail, gate: number): ReactNode {
  if (gate === 0) {
    if (query.origin === "rerun" || query.origin === "saved") {
      return <p>This used SQL from before, so no AI was needed.</p>;
    }
    if (query.generation_ms === null) return null;
    const tokens =
      query.input_tokens === null || query.output_tokens === null
        ? "Not reported"
        : `${formatNumber(query.input_tokens)} in, ${formatNumber(query.output_tokens)} out`;
    return (
      <div className="space-y-4">
        <Facts
          items={[
            ["AI model", query.llm_model ?? "Not reported"],
            ["Time", formatDuration(query.generation_ms)],
            ["Tokens", tokens],
            ["Asked", formatWhen(query.created_at)],
          ]}
        />
        {query.sql_explanation && (
          <p className="max-w-prose">
            <span className="text-muted">The AI explained it like this: </span>
            {query.sql_explanation}
          </p>
        )}
        {query.generated_sql && (
          <div>
            <h3 className="mb-1.5 text-sm font-medium">SQL as the AI wrote it</h3>
            <SqlBlock sql={query.generated_sql} />
          </div>
        )}
      </div>
    );
  }
  if (gate === 1) {
    if (query.validation_status === "rejected") {
      return <p>{query.error_message ?? "The safety check stopped this SQL."}</p>;
    }
    if (query.validation_status !== "passed") return null;
    return (
      <div className="space-y-4">
        <p className="max-w-prose">
          We read the SQL piece by piece, checked it, and wrote it out again ourselves. Only our
          version went to the database.
        </p>
        <Facts items={query.safety_checks.map(({ name, detail }) => [name, detail])} isChecked />
      </div>
    );
  }
  if (gate === 2) {
    if (query.row_count === null) return null;
    const items: [string, string][] = [
      ["Rows", formatNumber(query.row_count)],
      ["Time", formatDuration(query.execution_ms)],
      ["Tables", query.relevant_tables.join(", ") || "None"],
    ];
    if (query.result) items.push(["Rows are deleted on", formatWhen(query.result.expires_at)]);
    return (
      <div className="space-y-4">
        <p className="max-w-prose">
          It ran in a read-only session with a time limit. PostgreSQL itself refuses any change
          there.
        </p>
        <Facts items={items} />
      </div>
    );
  }
  if (!query.answer) return null;
  return (
    <div className="space-y-4">
      <p className="max-w-prose">
        {query.answer.source === "ai"
          ? "The AI wrote the answer. We compared its numbers with the ones below, which we computed from the rows."
          : "We computed this answer from the rows, without AI."}
      </p>
      {query.answer.facts.length > 0 && (
        <ul className="max-w-prose list-disc space-y-1 pl-5 text-sm">
          {query.answer.facts.map((fact) => (
            <li key={fact}>{fact}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Facts({ items, isChecked }: { items: [string, string][]; isChecked?: boolean }) {
  return (
    <dl className="grid gap-x-6 gap-y-4 text-sm sm:grid-cols-[repeat(auto-fit,minmax(10rem,1fr))]">
      {items.map(([name, text]) => (
        <div key={name} className="min-w-0">
          <dt className={isChecked ? "flex items-center gap-1.5 font-medium" : "text-muted"}>
            {isChecked && <Check size={16} aria-hidden />}
            {name}
          </dt>
          <dd className={`mt-0.5 break-words ${isChecked ? "text-muted" : ""}`}>{text}</dd>
        </div>
      ))}
    </dl>
  );
}
