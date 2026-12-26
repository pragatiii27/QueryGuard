export type Readiness = {
  status: "ok" | "unavailable";
  app_database: "ok" | "unavailable";
  migrations: "current" | "outdated" | "unknown";
  demo_database: "ok" | "unavailable";
};

function isReadiness(body: unknown): body is Readiness {
  return typeof body === "object" && body !== null && "app_database" in body;
}

/** A 503 still carries a useful body, so only an unreadable answer counts as an error. */
export async function fetchReadiness(signal?: AbortSignal): Promise<Readiness> {
  const response = await fetch("/api/v1/health/ready", { signal });
  const body: unknown = await response.json().catch(() => null);
  if (!isReadiness(body)) throw new Error("The API did not answer.");
  return body;
}
