import { CornerDownRight } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { Link } from "react-router";
import { isWorking, useLlmStatus, useStartQuery, useWorkspaceMutation } from "../api/hooks";
import type { ChartType, QueryDetail } from "../api/types";
import { Button, ErrorMessage, Field, Notice, value } from "../ui/forms";
import { formatNumber } from "../ui/format";
import { Dialog, Empty, Loading, Panel } from "../ui/page";
import { CHIP } from "./AskBar";
import { followUps } from "./followUps";
import { Reading } from "./Reading";
import { ResultTable } from "./ResultTable";
import { SqlBlock } from "./SqlBlock";
import { Trail } from "./Trail";

// The chart library is big, so it loads only when there is something to draw.
const ResultChart = lazy(() => import("./ResultChart"));

const CHART_NAMES: Record<ChartType, string> = {
  kpi: "Number",
  line: "Line",
  area: "Area",
  bar: "Bar",
  pie: "Pie",
};

export function QueryView({ query }: { query: QueryDetail }) {
  const isDone = !isWorking(query.status);
  const isAnswered = query.status === "succeeded";
  return (
    <article aria-label="Answer" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 pt-2">
        <div className="min-w-0">
          <Earlier query={query} />
          <h2 className="text-2xl font-semibold tracking-tight text-balance">{query.question}</h2>
          {query.reply && <p className="mt-1 text-muted">You added: {query.reply}</p>}
        </div>
        {isDone && <Actions query={query} />}
      </div>
      <Trail query={query} />
      <Outcome query={query} />
      {query.result && <Result query={query} result={query.result} />}
      {isAnswered && !query.result && (
        <Panel>
          <p>
            The rows of this answer have been deleted, as planned. Run it again to see fresh data.
          </p>
        </Panel>
      )}
      {query.executed_sql && <Reading query={query} />}
      {query.generated_sql && !query.executed_sql && isDone && (
        <Panel title="SQL that did not run">
          <SqlBlock sql={query.generated_sql} />
        </Panel>
      )}
      {isAnswered && query.connection_id && <FollowUp query={query} />}
    </article>
  );
}

function Earlier({ query }: { query: QueryDetail }) {
  if (!query.earlier_questions.length) return null;
  return (
    <nav aria-label="Earlier questions" className="mb-1.5">
      <ol className="space-y-0.5 text-sm">
        {query.earlier_questions.map((earlier) => (
          <li key={earlier.id} className="flex items-center gap-1.5 text-muted">
            <CornerDownRight size={14} aria-hidden className="shrink-0" />
            <Link to={`/ask/${earlier.id}`} className="truncate hover:text-ink hover:underline">
              {earlier.question}
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  );
}

function FollowUp({ query }: { query: QueryDetail }) {
  const [text, setText] = useState("");
  const { data: llm } = useLlmStatus();
  const ask = useStartQuery<string>((question) => ({
    path: "/queries/ask",
    method: "POST",
    body: { question, follow_up_to: query.id },
  }));
  const canAsk = llm?.is_configured === true && !ask.isPending;
  const submit = (question: string) => {
    if (question.trim() && canAsk) ask.mutate(question);
  };
  return (
    <section aria-label="Follow-up" className="space-y-3 pt-2">
      <form
        className="flex items-center gap-2 rounded-xl border border-line bg-surface p-1.5 pl-4 transition-colors focus-within:border-brand"
        onSubmit={(event) => {
          event.preventDefault();
          submit(text);
        }}
      >
        <input
          aria-label="Ask a follow-up"
          placeholder="Ask a follow-up about this answer"
          maxLength={2000}
          autoComplete="off"
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="min-w-0 flex-1 bg-transparent py-1.5 outline-none placeholder:text-muted"
        />
        <Button
          kind="primary"
          type="submit"
          className="rounded-lg py-2"
          disabled={!canAsk || !text.trim()}
        >
          {ask.isPending ? "Sending..." : "Follow up"}
        </Button>
      </form>
      <ErrorMessage error={ask.error} />
      <ul aria-label="Follow-ups to try" className="flex flex-wrap gap-2">
        {followUps(query).map((suggestion) => (
          <li key={suggestion}>
            <button
              type="button"
              className={CHIP}
              disabled={!canAsk}
              onClick={() => submit(suggestion)}
            >
              {suggestion}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Actions({ query }: { query: QueryDetail }) {
  const [isSaving, setIsSaving] = useState(false);
  const rerun = useStartQuery(() => ({ path: `/queries/${query.id}/rerun`, method: "POST" }));
  const save = useWorkspaceMutation<unknown, string>(
    (name) => ({ path: `/queries/${query.id}/save`, method: "POST", body: { name } }),
    () => setIsSaving(false),
  );
  if (query.validation_status !== "passed" || !query.connection_id) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {save.isSuccess && (
        <span role="status" className="text-sm text-brand">
          Query saved
        </span>
      )}
      {query.status === "succeeded" && !save.isSuccess && (
        <Button onClick={() => setIsSaving(true)}>Save query</Button>
      )}
      <Button onClick={() => rerun.mutate()} disabled={rerun.isPending}>
        Run again
      </Button>
      <ErrorMessage error={rerun.error} />
      {isSaving && (
        <Dialog title="Save query" onClose={() => setIsSaving(false)}>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              save.mutate(value(new FormData(event.currentTarget), "name"));
            }}
          >
            <Field
              label="Name"
              name="name"
              defaultValue={query.question.slice(0, 200)}
              maxLength={200}
            />
            <ErrorMessage error={save.error} />
            <Button kind="primary" type="submit" disabled={save.isPending}>
              Save query
            </Button>
          </form>
        </Dialog>
      )}
    </div>
  );
}

function Outcome({ query }: { query: QueryDetail }) {
  const { answer } = query;
  if (query.status === "needs_clarification") return <Clarification query={query} />;
  if (query.status === "cannot_answer") {
    return (
      <Panel title="This cannot be answered from the data">
        <p>{query.error_message}</p>
      </Panel>
    );
  }
  if (query.status === "rejected") {
    return (
      <Panel title="Blocked before it reached the database">
        <p>{query.error_message}</p>
        <p className="mt-2 text-sm text-muted">Nothing ran.</p>
      </Panel>
    );
  }
  if (query.status === "failed") return <Notice tone="bad">{query.error_message}</Notice>;
  if (!answer) return null;
  return (
    <section aria-label={answer.source === "ai" ? "Answer" : "Result in short"} className="py-3">
      <p className="max-w-[60ch] text-2xl leading-snug text-pretty">{answer.summary}</p>
      {answer.observations.length > 0 && (
        <ul className="mt-3 max-w-prose list-disc space-y-1 pl-5 text-muted">
          {answer.observations.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
      {answer.notices.length > 0 && (
        <div className="mt-4 space-y-2">
          {answer.notices.map((text) => (
            <Notice key={text}>{text}</Notice>
          ))}
        </div>
      )}
    </section>
  );
}

function Clarification({ query }: { query: QueryDetail }) {
  const reply = useStartQuery<string>((question) => ({
    path: "/queries/ask",
    method: "POST",
    body: { question, reply_to: query.id },
  }));
  return (
    <Panel title="One question first">
      <p className="mb-4">{query.clarification_question}</p>
      <form
        className="flex max-w-xl flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          reply.mutate(value(new FormData(event.currentTarget), "reply"));
        }}
      >
        <div className="min-w-60 flex-1">
          <Field label="Your reply" name="reply" maxLength={2000} autoComplete="off" />
        </div>
        <Button kind="primary" type="submit" disabled={reply.isPending}>
          Reply
        </Button>
      </form>
      <ErrorMessage error={reply.error} />
    </Panel>
  );
}

type ResultProps = { query: QueryDetail; result: NonNullable<QueryDetail["result"]> };

function Result({ query, result }: ResultProps) {
  const [view, setView] = useState<ChartType | "table">(query.chart?.type ?? "table");
  if (result.rows.length === 0) {
    return (
      <Panel title="Result">
        <Empty>No rows matched. Try a wider date range or fewer conditions.</Empty>
      </Panel>
    );
  }
  const views: (ChartType | "table")[] = [...(query.chart?.options ?? []), "table"];
  const rows = `${formatNumber(result.rows.length)} ${result.rows.length === 1 ? "row" : "rows"}`;
  return (
    <Panel
      flush
      title={query.is_truncated ? `First ${rows}` : rows}
      action={
        <div role="group" aria-label="Show as" className="flex rounded-md bg-sunken p-0.5">
          {views.map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={view === name}
              onClick={() => setView(name)}
              className={`rounded px-2.5 py-1 text-sm ${view === name ? "bg-brand font-medium text-brand-ink" : "text-muted hover:text-ink"}`}
            >
              {name === "table" ? "Table" : CHART_NAMES[name]}
            </button>
          ))}
        </div>
      }
    >
      {view === "table" || !query.chart ? (
        <ResultTable columns={result.columns} rows={result.rows} />
      ) : (
        <Suspense fallback={<Loading />}>
          <ResultChart
            chart={query.chart}
            type={view}
            columns={result.columns}
            rows={result.rows}
          />
        </Suspense>
      )}
    </Panel>
  );
}
