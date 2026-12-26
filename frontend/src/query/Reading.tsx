import { useState } from "react";
import type { QueryDetail } from "../api/types";
import { Panel } from "../ui/page";
import { CopyButton, SqlBlock } from "./SqlBlock";

/** The query in plain words next to its SQL. Each part of one points at its part of the other. */
export function Reading({ query }: { query: QueryDetail }) {
  const [picked, setPicked] = useState<number>();
  const [hovered, setHovered] = useState<number>();
  const parts = query.sql_parts;
  const shown = hovered ?? picked;
  const toggle = (index: number) => setPicked(picked === index ? undefined : index);

  if (!parts.length) {
    return (
      <Panel title="What the query does">
        <div className="space-y-4">
          <p className="max-w-prose">{query.sql_explanation}</p>
          {query.executed_sql && <SqlBlock sql={query.executed_sql} />}
          <Assumptions query={query} />
        </div>
      </Panel>
    );
  }
  return (
    <Panel flush title="What the query does">
      <div className="grid lg:grid-cols-2 lg:divide-x lg:divide-line">
        <div className="space-y-5 p-5">
          <p className="text-sm text-muted">
            These words are made from the SQL that ran. Pick a part to see its SQL.
          </p>
          <ul className="-ml-2 space-y-1 text-lg">
            {parts.map((part, index) => (
              <li key={index}>
                <button
                  type="button"
                  aria-pressed={picked === index}
                  onClick={() => toggle(index)}
                  onMouseEnter={() => setHovered(index)}
                  onMouseLeave={() => setHovered(undefined)}
                  className={`rounded-md px-2 py-1 text-left underline decoration-1 underline-offset-[5px] transition-colors ${shown === index ? "bg-brand text-brand-ink decoration-transparent" : "decoration-muted"}`}
                >
                  {part.words}
                </button>
              </li>
            ))}
          </ul>
          <Assumptions query={query} />
        </div>
        <div className="min-w-0 max-lg:border-t max-lg:border-line">
          <div className="flex items-center justify-between px-5 pt-3">
            <h3 className="text-sm text-muted">SQL that ran</h3>
            <CopyButton text={parts.map((part) => part.sql).join("\n")} />
          </div>
          <pre
            tabIndex={0}
            aria-label="SQL that ran"
            className="overflow-x-auto px-3 pt-2 pb-5 font-mono text-[13px] leading-relaxed"
          >
            {parts.map((part, index) => (
              <code
                key={index}
                data-shown={shown === index}
                onClick={() => toggle(index)}
                onMouseEnter={() => setHovered(index)}
                onMouseLeave={() => setHovered(undefined)}
                className={`block w-fit min-w-full cursor-pointer rounded px-2 transition-colors ${shown === index ? "bg-brand text-brand-ink" : shown === undefined ? "" : "text-muted"}`}
              >
                {part.sql}
              </code>
            ))}
          </pre>
        </div>
      </div>
    </Panel>
  );
}

function Assumptions({ query }: { query: QueryDetail }) {
  if (!query.assumptions.length) return null;
  return (
    <div className="text-sm">
      <h3 className="font-medium">The AI assumed</h3>
      <ul className="mt-1 max-w-prose list-disc space-y-1 pl-5">
        {query.assumptions.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
    </div>
  );
}
