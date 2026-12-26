// These tests replace fetch with a fake. The real API is covered by the backend tests.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { SystemStatus } from "./SystemStatus";

function renderWith(fetchImpl: () => Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(fetchImpl));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SystemStatus />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

const healthy = {
  status: "ok",
  app_database: "ok",
  migrations: "current",
  demo_database: "ok",
};

test("shows a loading state, then the real values", async () => {
  renderWith(async () => Response.json(healthy));
  expect(screen.getByRole("status")).toHaveTextContent("Checking");
  expect(await screen.findByText("current")).toBeInTheDocument();
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
});

test("a 503 still shows what is wrong and how to fix it", async () => {
  renderWith(async () =>
    Response.json({ ...healthy, status: "unavailable", migrations: "outdated" }, { status: 503 }),
  );
  expect(await screen.findByText("outdated")).toBeInTheDocument();
  expect(screen.getByText(/alembic upgrade head/)).toBeInTheDocument();
});

test.each([
  ["network failure", async () => Promise.reject(new TypeError("failed"))],
  ["proxy error page", async () => new Response("Bad gateway", { status: 502 })],
])("says the API is down on %s", async (_name, fetchImpl) => {
  renderWith(fetchImpl);
  expect(await screen.findByRole("alert")).toHaveTextContent("not answering");
});
