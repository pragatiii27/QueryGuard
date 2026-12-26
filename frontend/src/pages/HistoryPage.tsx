import { useDeferredValue, useState } from "react";
import { Link } from "react-router";
import { isWorking, useStartQuery, useWorkspaceQuery } from "../api/hooks";
import type { Page, QuerySummary } from "../api/types";
import { useActiveConnection } from "../layout/ActiveConnection";
import { Button, ErrorMessage, Select } from "../ui/forms";
import { formatDuration, formatWhen } from "../ui/format";
import { Empty, Loading, Pager, PageTitle, Panel } from "../ui/page";
import { QUERY_STATUS, QueryStatusLabel } from "../ui/status";

const PAGE = 20;
const FILTERS = [
  "succeeded",
  "needs_clarification",
  "cannot_answer",
  "rejected",
  "failed",
] as const;

export function HistoryPage() {
  const { connections } = useActiveConnection();
  const [filters, setFilters] = useState({ search: "", status: "", connection: "" });
  const [offset, setOffset] = useState(0);
  const applied = useDeferredValue(filters);

  const params = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
  if (applied.search.trim()) params.set("search", applied.search.trim());
  if (applied.status) params.set("status", applied.status);
  if (applied.connection) params.set("connection_id", applied.connection);
  const { data, error, isPending } = useWorkspaceQuery<Page<QuerySummary>>(`/queries?${params}`);
  const rerun = useStartQuery<string>((id) => ({ path: `/queries/${id}/rerun`, method: "POST" }));

  function change(part: Partial<typeof filters>) {
    setFilters({ ...filters, ...part });
    setOffset(0);
  }
  const isFiltered = Object.values(filters).some(Boolean);

  return (
    <>
      <PageTitle title="Query history" />
      <div className="mb-4 flex flex-wrap gap-2">
        <input
          type="search"
          aria-label="Search questions and SQL"
          placeholder="Search questions and SQL"
          value={filters.search}
          maxLength={200}
          onChange={(event) => change({ search: event.target.value })}
          className="min-w-60 flex-1 rounded-md border border-line bg-surface px-3 py-1.5 text-sm placeholder:text-muted"
        />
        <Select
          aria-label="Status"
          value={filters.status}
          onChange={(event) => change({ status: event.target.value })}
        >
          <option value="">Every status</option>
          {FILTERS.map((status) => (
            <option key={status} value={status}>
              {QUERY_STATUS[status].label}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Filter by database"
          value={filters.connection}
          onChange={(event) => change({ connection: event.target.value })}
        >
          <option value="">Every database</option>
          {connections.map((connection) => (
            <option key={connection.id} value={connection.id}>
              {connection.name}
            </option>
          ))}
        </Select>
      </div>
      <ErrorMessage error={error ?? rerun.error} />
      <Panel flush>
        {isPending && <Loading />}
        {data?.items.length === 0 && (
          <Empty>
            {isFiltered ? "Nothing matches these filters." : "No questions yet. Start with Ask AI."}
          </Empty>
        )}
        {data && data.items.length > 0 && (
          <div className="relative overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line bg-sunken text-left">
                  <th className="px-4 py-2 font-medium">Question</th>
                  <th className="px-4 py-2 font-medium">Status</th>
                  <th className="px-4 py-2 text-right font-medium">Rows</th>
                  <th className="px-4 py-2 text-right font-medium">Query time</th>
                  <th className="px-4 py-2 font-medium">Asked</th>
                  <th className="px-4 py-2">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((query) => (
                  <tr key={query.id} className="border-b border-line last:border-0">
                    <td className="min-w-64 px-4 py-2.5">
                      <Link to={`/ask/${query.id}`} className="hover:underline">
                        {query.question}
                      </Link>
                    </td>
                    <td className="px-4 py-2.5">
                      <QueryStatusLabel status={query.status} />
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">
                      {query.row_count?.toLocaleString() ?? ""}
                    </td>
                    <td className="px-4 py-2.5 text-right whitespace-nowrap tabular-nums">
                      {query.execution_ms === null ? "" : formatDuration(query.execution_ms)}
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap text-muted">
                      {formatWhen(query.created_at)}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {query.connection_id &&
                        query.row_count !== null &&
                        !isWorking(query.status) && (
                          <Button onClick={() => rerun.mutate(query.id)} disabled={rerun.isPending}>
                            Run again
                          </Button>
                        )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && <Pager total={data.total} limit={PAGE} offset={offset} onChange={setOffset} />}
      </Panel>
    </>
  );
}
