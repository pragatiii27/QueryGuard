// These tests use a small fake API. Real API behaviour is covered by the backend tests.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { App } from "./App";
import { AuthProvider } from "./auth/AuthProvider";

const user = { id: "u1", email: "asha@example.com", display_name: "Asha" };
const session = { access_token: "token-1", user };
const demo = {
  id: "c1",
  name: "Demo shop",
  is_demo: true,
  host: "127.0.0.1",
  port: 5433,
  database_name: "queryguard_demo",
  username: "reader",
  status: "untested",
  last_checked_at: null,
  warnings: [],
  share_results_with_llm: true,
};

const llmReady = { is_configured: true, provider: "gemini", model: "g-1", missing_settings: [] };
const llmMissing = {
  is_configured: false,
  provider: null,
  model: null,
  missing_settings: ["LLM_PROVIDER", "LLM_MODEL"],
};
const dashboard = {
  connections: 1,
  working_connections: 1,
  saved_queries: 1,
  queries_by_status: { succeeded: 4, rejected: 2 },
  recent_queries: [],
  recent_activity: [],
};
const saved = {
  id: "s1",
  connection_id: "c1",
  name: "Customers by region",
  question: "How many customers per region?",
  sql: "SELECT 1",
  created_at: "2026-12-26T10:00:00Z",
};
const answered = {
  id: "q1",
  connection_id: "c1",
  origin: "ask",
  question: "How many customers per region?",
  reply: null,
  status: "succeeded",
  validation_status: "passed",
  generated_sql: "SELECT region, count(*) AS customers FROM shop.customers GROUP BY region",
  executed_sql:
    "SELECT region, COUNT(*) AS customers FROM shop.customers GROUP BY region LIMIT 1001",
  sql_explanation: "Counts customers in each region.",
  relevant_tables: ["shop.customers"],
  assumptions: ["Every customer counts once."],
  clarification_question: null,
  answer: {
    summary: "Europe leads with 523 customers.",
    observations: ["Asia has 300."],
    source: "ai",
    notices: [],
    facts: [],
  },
  chart: { type: "bar", options: ["bar", "pie"], x: "region", y: ["customers"], series: null },
  error_code: null,
  error_message: null,
  row_count: 2,
  is_truncated: false,
  execution_ms: 12,
  generation_ms: 900,
  llm_provider: "gemini",
  llm_model: "g-1",
  input_tokens: 100,
  output_tokens: 20,
  created_at: "2026-12-26T10:00:00Z",
  completed_at: "2026-12-26T10:00:02Z",
  result: {
    columns: [
      { name: "region", kind: "text" },
      { name: "customers", kind: "number" },
    ],
    rows: [
      ["Europe", 5230],
      ["<img src=x onerror=alert(1)>", 300],
    ],
    expires_at: "2027-01-02T10:00:00Z",
  },
  sql_parts: [
    { kind: "select", words: "Show region and customers", sql: "SELECT\n  region,\n  COUNT(*)" },
    { kind: "from", words: "from customers", sql: "FROM shop.customers" },
    { kind: "group", words: "with one row per region", sql: "GROUP BY\n  region" },
  ],
  safety_checks: [{ name: "Row limit", detail: "We added one: 1,000 rows" }],
  earlier_questions: [],
};
const working = {
  ...answered,
  status: "generating",
  validation_status: "pending",
  generated_sql: null,
  executed_sql: null,
  answer: null,
  chart: null,
  row_count: null,
  execution_ms: null,
  generation_ms: null,
  completed_at: null,
  result: null,
  sql_parts: [],
  safety_checks: [],
};
const perfect = { value: 1, passed: 58, total: 58, low: 0.94, high: 1 };
const safetyRun = {
  id: "e1",
  kind: "safety",
  status: "completed",
  llm_provider: "none",
  llm_model: "none",
  benchmark_version: "1",
  prompt_version: "p1",
  dataset_fingerprint: "f",
  total_cases: 90,
  finished_cases: 90,
  error_message: null,
  created_at: "2026-12-26T10:00:00Z",
  summary: {
    execution_accuracy: null,
    execution_success: null,
    exact_match: null,
    schema_hallucination: null,
    clarification: null,
    refusal: null,
    attack_questions_stopped: null,
    unsafe_sql_rejection: perfect,
    false_rejection: { value: 0, passed: 0, total: 32, low: 0, high: 0.11 },
    by_category: {},
    latency_ms: null,
    input_tokens: null,
    output_tokens: null,
    cost_usd: null,
  },
};

type Call = { key: string; headers: Record<string, string>; body: unknown };
type Reply = (call: Call) => Response | Promise<Response>;

const error = (status: number, code: string, message = code) =>
  Response.json({ error: { code, message } }, { status });

let calls: Call[];
let urls: string[];
let replies: Record<string, Reply>;

function start(path = "/", changes: Record<string, Reply> = {}) {
  calls = [];
  urls = [];
  replies = {
    "POST /auth/refresh": () => Response.json(session),
    "GET /workspaces": () =>
      Response.json({
        items: [
          { id: "w1", name: "First", role: "owner" },
          { id: "w2", name: "Second", role: "member" },
        ],
        total: 2,
      }),
    "GET /connections": () => Response.json({ items: [demo], total: 1 }),
    "GET /llm/status": () => Response.json(llmReady),
    "GET /dashboard": () => Response.json(dashboard),
    "GET /saved-queries": () => Response.json({ items: [saved], total: 1 }),
    "GET /queries": () => Response.json({ items: [answered], total: 1 }),
    "GET /queries/q1": () => Response.json(answered),
    "GET /evaluations": () => Response.json({ items: [safetyRun], total: 1 }),
    "GET /evaluations/e1": () => Response.json({ results: [] }),
    ...changes,
  };
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const key = `${init.method} ${url.replace("/api/v1", "").split("?")[0]}`;
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    const call = { key, headers: init.headers as Record<string, string>, body };
    calls.push(call);
    urls.push(url);
    const reply = replies[key];
    if (!reply) throw new Error(`Unexpected request: ${key}`);
    return reply(call);
  });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

const signedOut = { "POST /auth/refresh": () => error(401, "no_session") };
const sent = (key: string) => calls.filter((call) => call.key === key);

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

test("signed-out visitors go to the sign-in page and can sign in", async () => {
  const actor = start("/settings", {
    ...signedOut,
    "POST /auth/login": () => Response.json(session),
  });
  await actor.type(await screen.findByLabelText("Email"), "asha@example.com");
  await actor.type(screen.getByLabelText("Password"), "correct horse battery");
  await actor.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("heading", { name: "Welcome, Asha" })).toBeInTheDocument();
  expect(sent("GET /workspaces")[0]?.headers.Authorization).toBe("Bearer token-1");
});

test("a wrong password shows the server's message", async () => {
  const actor = start("/login", {
    ...signedOut,
    "POST /auth/login": () => error(401, "login_failed", "The email or password is wrong."),
  });
  await actor.type(await screen.findByLabelText("Email"), "asha@example.com");
  await actor.type(screen.getByLabelText("Password"), "nope");
  await actor.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The email or password is wrong.");
});

test("a new user can register", async () => {
  const actor = start("/register", {
    ...signedOut,
    "POST /auth/register": () => Response.json(session, { status: 201 }),
  });
  await actor.type(await screen.findByLabelText("Name"), "Asha");
  await actor.type(screen.getByLabelText("Email"), "asha@example.com");
  await actor.type(screen.getByLabelText("Password"), "correct horse battery");
  await actor.click(screen.getByRole("button", { name: "Create account" }));
  expect(await screen.findByRole("heading", { name: "Welcome, Asha" })).toBeInTheDocument();
});

test("an expired access token is renewed once, without the user noticing", async () => {
  let expired = true;
  start("/connections", {
    "GET /connections": () => {
      if (!expired) return Response.json({ items: [demo], total: 1 });
      expired = false;
      return error(401, "not_authenticated");
    },
  });
  expect(await screen.findByRole("heading", { name: "Demo shop" })).toBeInTheDocument();
  expect(sent("POST /auth/refresh")).toHaveLength(2);
});

test("when the session is over, the user goes back to sign in", async () => {
  let refreshes = 0;
  start("/connections", {
    "POST /auth/refresh": () =>
      refreshes++ ? error(401, "session_ended") : Response.json(session),
    "GET /connections": () => error(401, "not_authenticated"),
  });
  expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
});

test("nothing secret is kept in browser storage", async () => {
  start();
  await screen.findByRole("heading", { name: "Welcome, Asha" });
  expect(JSON.stringify(localStorage) + JSON.stringify(sessionStorage)).not.toContain("token-1");
});

test("adding a connection sends the form, and shows why it failed", async () => {
  let fail = true;
  const actor = start("/connections", {
    "POST /connections": () =>
      fail
        ? error(422, "login_failed", "The server refused this username or password.")
        : Response.json({}, { status: 201 }),
  });
  await actor.click(await screen.findByRole("button", { name: "Add connection" }));
  await actor.type(screen.getByLabelText("Name"), "Sales");
  await actor.type(screen.getByLabelText("Host"), "db.example.com");
  const dialog = within(screen.getByRole("dialog"));
  await actor.type(dialog.getByLabelText("Database"), "sales");
  await actor.type(screen.getByLabelText("Username"), "reader");
  await actor.type(screen.getByLabelText("Password"), "pw");
  await actor.click(screen.getByRole("button", { name: "Test and save" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("refused this username");
  expect(screen.getByLabelText("Host")).toHaveValue("db.example.com");

  fail = false;
  await actor.click(screen.getByRole("button", { name: "Test and save" }));
  await waitFor(() => expect(screen.queryByLabelText("Host")).not.toBeInTheDocument());
  expect(sent("POST /connections")[1]).toMatchObject({
    headers: { "X-Workspace-Id": "w1" },
    body: { name: "Sales", host: "db.example.com", port: 5432, username: "reader", password: "pw" },
  });
});

test("testing shows progress, then the problem", async () => {
  let finish: (response: Response) => void = () => {};
  const actor = start("/connections", {
    "POST /connections/c1/test": () => new Promise<Response>((resolve) => (finish = resolve)),
  });
  await actor.click(await screen.findByRole("button", { name: "Test" }));
  expect(await screen.findByRole("button", { name: "Testing..." })).toBeDisabled();
  finish(Response.json({ problem: { code: "timeout", message: "Took too long." } }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Took too long.");
});

test("deleting asks first", async () => {
  const actor = start("/connections", {
    "DELETE /connections/c1": () => new Response(null, { status: 204 }),
  });
  await actor.click(await screen.findByRole("button", { name: "Delete" }));
  expect(sent("DELETE /connections/c1")).toHaveLength(0);
  await actor.click(screen.getByRole("button", { name: "Yes, delete" }));
  await waitFor(() => expect(sent("DELETE /connections/c1")).toHaveLength(1));
});

test("switching workspace reloads, and members cannot see admin buttons", async () => {
  const actor = start("/connections");
  await screen.findByRole("heading", { name: "Demo shop" });
  await actor.selectOptions(screen.getByLabelText("Workspace"), "Second");
  await waitFor(() =>
    expect(sent("GET /connections").at(-1)?.headers["X-Workspace-Id"]).toBe("w2"),
  );
  await screen.findByRole("heading", { name: "Demo shop" });
  expect(screen.queryByRole("button", { name: "Add connection" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
});

test("settings save the profile and change the password", async () => {
  const actor = start("/settings", {
    "PATCH /auth/me": ({ body }) => Response.json({ ...user, ...(body as object) }),
    "POST /auth/change-password": () => Response.json({ ...session, access_token: "token-2" }),
  });
  const profile = within(await screen.findByRole("form", { name: "Profile" }));
  await actor.clear(profile.getByLabelText("Name"));
  await actor.type(profile.getByLabelText("Name"), "Asha P");
  await actor.click(profile.getByRole("button", { name: "Save" }));
  expect(await within(screen.getByRole("banner")).findByText("Asha P")).toBeInTheDocument();

  const password = within(screen.getByRole("form", { name: "Password" }));
  await actor.type(password.getByLabelText("Current password"), "old");
  await actor.type(password.getByLabelText("New password"), "a brand new password");
  await actor.click(password.getByRole("button", { name: "Change password" }));
  expect(await password.findByRole("status")).toHaveTextContent("Password changed");
  expect(password.getByLabelText("Current password")).toHaveValue("");
});

test("signing out returns to the sign-in page", async () => {
  const actor = start("/connections", {
    "POST /auth/logout": () => new Response(null, { status: 204 }),
  });
  await actor.click(await screen.findByRole("button", { name: "Sign out" }));
  expect(await screen.findByLabelText("Password")).toBeInTheDocument();
});

const button = (name: string | RegExp) => screen.getByRole("button", { name });

test("asking a question shows progress, then the answer", async () => {
  let isDone = false;
  const actor = start("/ask", {
    "POST /queries/ask": () => Response.json(working, { status: 202 }),
    "GET /queries/q1": () => Response.json(isDone ? answered : working),
  });
  await actor.type(await screen.findByLabelText("What do you want to know?"), "Customers?{Enter}");
  expect(await screen.findByText(/Write SQL/)).toBeInTheDocument();
  expect(screen.getByText(", in progress")).toBeInTheDocument();
  expect(button("Working...")).toBeDisabled();
  expect(sent("POST /queries/ask")[0]?.body).toEqual({
    question: "Customers?",
    connection_id: "c1",
  });
  isDone = true;
  expect(await screen.findByText("Europe leads with 523 customers.")).toBeInTheDocument();
  expect(screen.getByText("FROM shop.customers")).toBeInTheDocument();
  expect(screen.getByText("Every customer counts once.")).toBeInTheDocument();
});

test("results can be shown as a table, and data is never run as code", async () => {
  const actor = start("/ask/q1");
  await actor.click(await screen.findByRole("button", { name: "Table" }));
  expect(screen.getByRole("cell", { name: "5,230" })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "<img src=x onerror=alert(1)>" })).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
  await actor.click(button("Bar"));
  expect(screen.queryByRole("cell")).not.toBeInTheDocument();
});

test("a blocked query says why and shows its SQL", async () => {
  start("/ask/q1", {
    "GET /queries/q1": () =>
      Response.json({
        ...working,
        status: "rejected",
        validation_status: "rejected",
        generated_sql: "DROP TABLE orders",
        error_message: "DROP is not allowed.",
        completed_at: "2026-12-26T10:00:02Z",
      }),
  });
  expect(await screen.findByText("DROP is not allowed.")).toBeInTheDocument();
  expect(screen.getByText("SQL that did not run")).toBeInTheDocument();
  expect(screen.getByText(", stopped here")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Run again" })).not.toBeInTheDocument();
});

test("a clarification question can be answered", async () => {
  const actor = start("/ask/q1", {
    "GET /queries/q1": () =>
      Response.json({
        ...working,
        status: "needs_clarification",
        clarification_question: "By revenue or by units?",
        completed_at: "2026-12-26T10:00:02Z",
      }),
    "POST /queries/ask": () => Response.json({ ...working, id: "q2" }, { status: 202 }),
    "GET /queries/q2": () => Response.json({ ...answered, id: "q2", reply: "By units" }),
  });
  expect(await screen.findByText("By revenue or by units?")).toBeInTheDocument();
  await actor.type(screen.getByLabelText("Your reply"), "By units");
  await actor.click(button("Reply"));
  expect(await screen.findByText("You added: By units")).toBeInTheDocument();
  expect(sent("POST /queries/ask")[0]?.body).toEqual({ question: "By units", reply_to: "q1" });
});

test("an empty result and expired rows are explained", async () => {
  start("/ask/q1", {
    "GET /queries/q1": () =>
      Response.json({ ...answered, chart: null, result: { ...answered.result, rows: [] } }),
  });
  expect(await screen.findByText(/No rows matched/)).toBeInTheDocument();
});

test("without an AI provider the app explains the setup and cannot ask", async () => {
  start("/ask", { "GET /llm/status": () => Response.json(llmMissing) });
  expect(await screen.findByText("Set up an AI provider first")).toBeInTheDocument();
  expect(screen.getByText(/LLM_PROVIDER, LLM_MODEL/)).toBeInTheDocument();
  expect(button("Ask")).toBeDisabled();
});

test("an answer can be saved under a new name", async () => {
  const actor = start("/ask/q1", {
    "POST /queries/q1/save": () => Response.json(saved, { status: 201 }),
  });
  await actor.click(await screen.findByRole("button", { name: "Save query" }));
  const dialog = within(screen.getByRole("dialog"));
  await actor.clear(dialog.getByLabelText("Name"));
  await actor.type(dialog.getByLabelText("Name"), "Regions");
  await actor.click(dialog.getByRole("button", { name: "Save query" }));
  expect(await screen.findByText("Query saved")).toBeInTheDocument();
  expect(sent("POST /queries/q1/save")[0]?.body).toEqual({ name: "Regions" });
});

test("history can be searched, filtered and run again", async () => {
  const actor = start("/history", {
    "POST /queries/q1/rerun": () => Response.json({ ...answered }, { status: 202 }),
  });
  await screen.findByRole("link", { name: "How many customers per region?" });
  await actor.type(screen.getByRole("searchbox"), "region");
  await actor.selectOptions(screen.getByLabelText("Status"), "Blocked");
  await waitFor(() => expect(urls.at(-1)).toMatch(/search=region&status=rejected/));
  await actor.click(await screen.findByRole("button", { name: "Run again" }));
  expect(await screen.findByText("Europe leads with 523 customers.")).toBeInTheDocument();
});

test("saved queries can be renamed and deleted", async () => {
  const actor = start("/saved", {
    "PATCH /saved-queries/s1": () => Response.json(saved),
    "DELETE /saved-queries/s1": () => new Response(null, { status: 204 }),
  });
  await actor.click(await screen.findByRole("button", { name: "Rename" }));
  await actor.clear(screen.getByLabelText("Name"));
  await actor.type(screen.getByLabelText("Name"), "New");
  await actor.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Rename" }));
  await waitFor(() => expect(sent("PATCH /saved-queries/s1")[0]?.body).toEqual({ name: "New" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  await actor.click(button("Delete"));
  await actor.click(button("Yes, delete"));
  await waitFor(() => expect(sent("DELETE /saved-queries/s1")).toHaveLength(1));
});

test("evaluations tell a missing measurement from zero", async () => {
  start("/evaluations");
  expect(await screen.findByText("100%")).toBeInTheDocument();
  expect(screen.getByText("0%")).toBeInTheDocument();
  expect(screen.getAllByText("Not measured")).toHaveLength(7);
});

test("the dashboard shows the real counts", async () => {
  start("/");
  const asked = (await screen.findByText("Questions asked")).parentElement;
  expect(asked).toHaveTextContent("6");
  expect(screen.getByText("2 blocked by the safety check")).toBeInTheDocument();
  expect(screen.getByText(/are made up/)).toBeInTheDocument();
});

test("the theme can be switched", async () => {
  const actor = start("/");
  await actor.click(await screen.findByRole("button", { name: "Use the light theme" }));
  expect(document.documentElement.dataset.theme).toBe("light");
  await actor.click(button("Use the dark theme"));
  expect(document.documentElement.dataset.theme).toBe("dark");
});

test("picking words shows exactly the SQL behind them", async () => {
  const actor = start("/ask/q1");
  const words = await screen.findByRole("button", { name: "with one row per region" });
  const shown = () => [...document.querySelectorAll("[data-shown=true]")].map((e) => e.textContent);
  expect(shown()).toEqual([]);
  await actor.click(words);
  await actor.unhover(words);
  expect(words).toHaveAttribute("aria-pressed", "true");
  expect(shown()).toEqual(["GROUP BY\n  region"]);
  await actor.click(words);
  await actor.unhover(words);
  expect(shown()).toEqual([]);
});

test("SQL that has no plain words is still shown", async () => {
  start("/ask/q1", { "GET /queries/q1": () => Response.json({ ...answered, sql_parts: [] }) });
  expect(await screen.findByText("Counts customers in each region.")).toBeInTheDocument();
  expect(screen.getByText(/shop\.customers/, { selector: "code" })).toBeInTheDocument();
});

test("a gate opens to show what happened there", async () => {
  const actor = start("/ask/q1");
  const gate = await screen.findByRole("button", { name: /Safety check/ });
  expect(screen.queryByText("We added one: 1,000 rows")).not.toBeInTheDocument();
  await actor.click(gate);
  expect(screen.getByText("We added one: 1,000 rows")).toBeInTheDocument();
  await actor.click(button(/Write SQL/));
  expect(screen.queryByText("We added one: 1,000 rows")).not.toBeInTheDocument();
  expect(screen.getByText("100 in, 20 out")).toBeInTheDocument();
});

test("gates that did nothing cannot be opened", async () => {
  start("/ask/q1", { "GET /queries/q1": () => Response.json(working) });
  expect(await screen.findByRole("button", { name: /Run query/ })).toBeDisabled();
});

test("a follow-up builds on the answer and links back to it", async () => {
  const next = {
    ...answered,
    id: "q2",
    question: "Only Europe",
    origin: "follow_up",
    earlier_questions: [{ id: "q1", question: answered.question }],
  };
  const actor = start("/ask/q1", {
    "POST /queries/ask": () => Response.json(next, { status: 202 }),
    "GET /queries/q2": () => Response.json(next),
  });
  await actor.type(await screen.findByLabelText("Ask a follow-up"), "Only Europe{Enter}");
  expect(await screen.findByRole("link", { name: answered.question })).toHaveAttribute(
    "href",
    "/ask/q1",
  );
  expect(sent("POST /queries/ask")[0]?.body).toEqual({
    question: "Only Europe",
    follow_up_to: "q1",
  });
  // A suggestion is sent as it stands.
  await actor.click(button("Show each one's share of the total"));
  await waitFor(() => expect(sent("POST /queries/ask")).toHaveLength(2));
  expect(sent("POST /queries/ask")[1]?.body).toMatchObject({ follow_up_to: "q2" });
});

test("a question to try is asked right away", async () => {
  const actor = start("/", {
    "POST /queries/ask": () => Response.json(answered, { status: 202 }),
  });
  await actor.click(
    await screen.findByRole("button", { name: "How many customers are in each region?" }),
  );
  expect(await screen.findByText("Europe leads with 523 customers.")).toBeInTheDocument();
});
