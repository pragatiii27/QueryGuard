import { ArrowUp, LoaderCircle } from "lucide-react";
import { type KeyboardEvent, useState } from "react";
import { useLlmStatus, useStartQuery, useWorkspaceQuery } from "../api/hooks";
import type { Connection, Schema } from "../api/types";
import { useActiveConnection } from "../layout/ActiveConnection";
import { ErrorMessage } from "../ui/forms";
import { Panel } from "../ui/page";

const DEMO_QUESTIONS = [
  "What was our revenue per month in 2026?",
  "Which 10 products bring in the most revenue?",
  "How many customers are in each region?",
  "What percentage of orders were returned, per category?",
  "How did revenue per customer segment change from 2025 to 2026?",
];

/** Enter sends, Shift+Enter makes a new line. */
export function sendOnEnter(send: () => void) {
  return (event: KeyboardEvent) => {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    send();
  };
}

type AskBarProps = { isWorking?: boolean; showExamples?: boolean };

/** The one place where a new question starts. */
export function AskBar({ isWorking = false, showExamples = false }: AskBarProps) {
  const { active, isLoading } = useActiveConnection();
  const { data: llm } = useLlmStatus();
  const [question, setQuestion] = useState("");
  const ask = useStartQuery<string>((text) => ({
    path: "/queries/ask",
    method: "POST",
    body: { question: text, connection_id: active?.id },
  }));
  if (isLoading) return null;
  if (!active) {
    return (
      <Panel title="Add a database first">
        <p>There is nothing to ask yet. Add one under Databases.</p>
      </Panel>
    );
  }

  const isBusy = ask.isPending || isWorking;
  const canAsk = llm?.is_configured === true && !isBusy;
  const submit = (text: string) => {
    if (text.trim() && canAsk) ask.mutate(text, { onSuccess: () => setQuestion("") });
  };
  return (
    <div>
      <form
        className="rounded-2xl border border-line bg-surface p-2 pl-5 transition-colors focus-within:border-brand"
        onSubmit={(event) => {
          event.preventDefault();
          submit(question);
        }}
      >
        <label htmlFor="question" className="sr-only">
          What do you want to know?
        </label>
        <div className="flex items-end gap-3">
          <textarea
            id="question"
            rows={1}
            maxLength={2000}
            value={question}
            placeholder={`Ask ${active.name} anything`}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={sendOnEnter(() => submit(question))}
            className="field-sizing-content max-h-48 min-h-12 min-w-0 flex-1 resize-none bg-transparent py-2.5 text-xl outline-none placeholder:text-muted"
          />
          <button
            type="submit"
            disabled={!canAsk || !question.trim()}
            className="inline-flex h-12 shrink-0 items-center gap-2 rounded-xl bg-brand px-5 font-medium text-brand-ink transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {isBusy ? (
              <LoaderCircle size={18} aria-hidden className="animate-spin" />
            ) : (
              <ArrowUp size={18} aria-hidden />
            )}
            {isBusy ? "Working..." : "Ask"}
          </button>
        </div>
      </form>
      <ErrorMessage error={ask.error} />
      {showExamples && <Examples connection={active} canAsk={canAsk} onPick={submit} />}
    </div>
  );
}

export const CHIP =
  "rounded-full border border-line bg-surface px-3.5 py-1.5 text-left text-sm transition-colors hover:border-brand disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:border-line";

type ExamplesProps = {
  connection: Connection;
  canAsk: boolean;
  onPick: (question: string) => void;
};

function Examples({ connection, canAsk, onPick }: ExamplesProps) {
  const schema = useWorkspaceQuery<Schema>(`/connections/${connection.id}/schema`, {
    enabled: !connection.is_demo,
  });
  const tables = schema.data?.tables.filter((table) => table.is_included).slice(0, 4) ?? [];
  const questions = connection.is_demo
    ? DEMO_QUESTIONS
    : tables.map((table) => `How many rows are in ${table.schema_name}.${table.name}?`);
  if (!questions.length) return null;
  return (
    <ul aria-label="Questions to try" className="mt-4 flex flex-wrap gap-2">
      {questions.map((text) => (
        <li key={text}>
          <button type="button" className={CHIP} disabled={!canAsk} onClick={() => onPick(text)}>
            {text}
          </button>
        </li>
      ))}
    </ul>
  );
}
