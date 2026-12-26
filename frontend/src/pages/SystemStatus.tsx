import { useQuery } from "@tanstack/react-query";
import { fetchReadiness } from "../api/health";

const HELP: Record<string, string> = {
  unavailable: "Check that PostgreSQL is running and that setup finished.",
  outdated: "Run the migrations: uv run alembic upgrade head",
  unknown: "Cannot be checked until the app database is up.",
};

function Row({ label, value }: { label: string; value: string }) {
  const good = value === "ok" || value === "current";
  return (
    <div className="border-t border-line py-3">
      <div className="flex justify-between gap-4">
        <dt>{label}</dt>
        <dd className={good ? "text-brand" : "font-medium text-bad"}>{value}</dd>
      </div>
      {!good && <p className="mt-1 text-sm text-muted">{HELP[value]}</p>}
    </div>
  );
}

/** Developer page: is the local setup complete? */
export function SystemStatus() {
  const { data, isPending, isError } = useQuery({
    queryKey: ["readiness"],
    queryFn: ({ signal }) => fetchReadiness(signal),
    refetchInterval: 5000,
    retry: false,
  });

  return (
    <main className="mx-auto max-w-md px-4 py-12">
      <h1 className="text-xl font-semibold">QueryGuard AI</h1>
      <p className="mt-1 mb-6 text-muted">Local setup check</p>
      {isPending && <p role="status">Checking...</p>}
      {isError && (
        <p role="alert" className="text-bad">
          The API is not answering. Start it on port 8000, and this page will update by itself.
        </p>
      )}
      {data && !isError && (
        <dl>
          <Row label="App database" value={data.app_database} />
          <Row label="Migrations" value={data.migrations} />
          <Row label="Demo database" value={data.demo_database} />
        </dl>
      )}
    </main>
  );
}
