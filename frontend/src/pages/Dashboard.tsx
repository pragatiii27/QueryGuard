import { Link } from "react-router";
import { useWorkspaceQuery } from "../api/hooks";
import type { Dashboard as Data, Page, SavedQuery } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { useActiveConnection } from "../layout/ActiveConnection";
import { AskBar } from "../query/AskBar";
import { AiSetup } from "../ui/AiSetup";
import { ErrorMessage } from "../ui/forms";
import { formatNumber, formatWhen } from "../ui/format";
import { Empty, Loading, PageTitle, Panel } from "../ui/page";
import { QueryStatusLabel } from "../ui/status";

const ACTIVITY: Record<string, [done: string, failed: string]> = {
  "workspace.create": ["created this workspace", "could not create the workspace"],
  "connection.create": ["added a database", "could not add a database"],
  "connection.test": ["tested a database", "tested a database, and it failed"],
  "connection.update": ["changed a database's rules", "could not change a database"],
  "connection.refresh_schema": ["refreshed a list of tables", "could not refresh the tables"],
  "connection.delete": ["deleted a database", "could not delete a database"],
  "query.generate": ["asked the AI", "asked the AI, and got no usable answer"],
  "sql.validate": ["had SQL pass the safety check", "had SQL stopped by the safety check"],
  "query.execute": ["ran a query", "had a query fail"],
  "saved_query.create": ["saved a query", "could not save a query"],
  "saved_query.rename": ["renamed a saved query", "could not rename a query"],
  "saved_query.delete": ["deleted a saved query", "could not delete a query"],
};
const LINK = "text-sm text-brand hover:underline";

export function Dashboard() {
  const { user } = useAuth();
  const { active } = useActiveConnection();
  const { data, error } = useWorkspaceQuery<Data>("/dashboard");
  const saved = useWorkspaceQuery<Page<SavedQuery>>("/saved-queries?limit=5");
  if (error) return <ErrorMessage error={error} />;
  if (!data) return <Loading />;

  const counts = data.queries_by_status;
  const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
  const figures: [string, number, string][] = [
    ["Databases", data.connections, `${data.working_connections} passed their last test`],
    ["Questions asked", total, "In this workspace"],
    ["Answered", counts.succeeded ?? 0, `${counts.rejected ?? 0} blocked by the safety check`],
    ["Saved queries", data.saved_queries, "Ready to run again"],
  ];
  return (
    <>
      <PageTitle title={`Welcome, ${user?.display_name}`} />
      <div className="space-y-6">
        <AiSetup />
        <AskBar showExamples />
        <Panel flush>
          <dl className="grid grid-cols-2 lg:grid-cols-4 lg:divide-x lg:divide-line">
            {figures.map(([label, value, note]) => (
              <div key={label} className="p-5">
                <dt className="text-sm text-muted">{label}</dt>
                <dd className="mt-1 text-4xl font-semibold tracking-tight">
                  {formatNumber(value)}
                </dd>
                <dd className="mt-1 text-sm text-muted">{note}</dd>
              </div>
            ))}
          </dl>
        </Panel>
        {active?.is_demo && (
          <p className="text-sm text-muted">
            You are using the demo shop. Its customers and orders are made up. For this data, today
            is December 31, 2026.
          </p>
        )}
        <div className="grid items-start gap-4 lg:grid-cols-[3fr_2fr]">
          <Panel
            flush
            title="Recent questions"
            action={
              <Link to="/history" className={LINK}>
                See all
              </Link>
            }
          >
            {data.recent_queries.length === 0 && (
              <Empty>No questions yet. Ask one, and it shows up here.</Empty>
            )}
            <ul className="divide-y divide-line">
              {data.recent_queries.map((query) => (
                <li key={query.id} className="flex items-center justify-between gap-4 px-4 py-3">
                  <Link to={`/ask/${query.id}`} className="min-w-0 truncate hover:underline">
                    {query.question}
                  </Link>
                  <QueryStatusLabel status={query.status} />
                </li>
              ))}
            </ul>
          </Panel>
          <div className="space-y-4">
            <Panel
              flush
              title="Saved queries"
              action={
                <Link to="/saved" className={LINK}>
                  See all
                </Link>
              }
            >
              {saved.data?.items.length === 0 && <Empty>Save an answer to keep its SQL.</Empty>}
              <ul className="divide-y divide-line">
                {saved.data?.items.map((item) => (
                  <li key={item.id} className="truncate px-4 py-2.5 text-sm">
                    {item.name}
                  </li>
                ))}
              </ul>
            </Panel>
            <Panel flush title="Recent activity">
              <ul className="divide-y divide-line">
                {data.recent_activity.map((event) => {
                  const words = ACTIVITY[event.action];
                  const text = words?.[event.outcome === "success" ? 0 : 1] ?? event.action;
                  return (
                    <li key={event.id} className="px-4 py-2.5 text-sm">
                      {event.user_name ?? "Someone"} {text}
                      <span className="block text-muted">{formatWhen(event.created_at)}</span>
                    </li>
                  );
                })}
              </ul>
            </Panel>
          </div>
        </div>
      </div>
    </>
  );
}
