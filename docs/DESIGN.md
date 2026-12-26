# QueryGuard AI: design

## 1. What we are building

People ask a question in plain English and get an answer from their own database. They can always see the SQL and the checks it passed.

The hard part is not writing SQL. A model does that well enough. The hard part is **running SQL that nobody has reviewed, and knowing whether the answer is right**. So most of the work goes into the validator, the database limits, and the benchmark.

Two rules shape everything:

- Text from the model is untrusted input, like text from a stranger on the internet.
- A wrong answer that looks right is worse than an error.

## 2. Weak spots in the spec, and the fixes

| # | Problem | Fix |
|---|---|---|
| 1 | **"Read-only role is the main boundary" is true only for the demo.** Customers bring their own login, and it may be an admin. | The connection test checks what the role can do. Superusers are refused. Write access gives a clear warning. Every query also runs in a `READ ONLY` transaction. |
| 2 | **Letting users enter a host lets them scan our network.** They could point it at internal servers. The spec does not mention this. | Resolve the host once, block private and cloud-metadata addresses in production, and connect to the address we checked. |
| 3 | **`SELECT` only is not enough.** `WITH x AS (DELETE ... RETURNING *) SELECT ...` is a `SELECT` on the outside. | Walk the whole syntax tree. Allow known node types and functions, and refuse everything else. A block list always misses something. |
| 4 | **Row limits do not limit work.** `SELECT count(*)` over three joined tables returns one row and can run for hours. | Ask PostgreSQL for the plan cost first (`EXPLAIN`), refuse huge ones, and keep the timeout as backup. |
| 5 | **A prompt that says "do not invent numbers" is not a control.** | Compute totals and comparisons in code. Check every number in the answer against the results. If one does not match, drop the text and show the table. |
| 6 | **Explaining results sends customer data to the LLM provider.** | Off by default per connection. The demo turns it on. With it off, users still get the table, chart and SQL. |
| 7 | **Asking takes seconds, and running a benchmark takes minutes.** One HTTP request is too fragile for that. | Both return `202` and an ID right away. The page polls for the real stage. |
| 8 | **Exact-match SQL is a poor score.** Many different queries are correct. | Compare the returned rows. Report exact match only as a side number. |
| 9 | **"Unsafe query rejection" would be measured on the wrong thing.** Good models rarely write `DROP`, so the validator would look perfect without being tested. | Send attack SQL straight to the validator. Score model behaviour separately. |
| 10 | **30 questions is a small test.** At 27 out of 30, the true score could be anywhere from about 74% to 97%. | Aim for 60 or more, always show the range, and keep some questions out of prompt tuning. |
| 11 | **The phase order builds the generator before its safety check.** | Swap Phases 4 and 5. The validator comes first. |
| 12 | **The UI arrives in Phase 9, so problems show up late.** | Each phase adds a plain working screen. Phase 9 is for polish. |
| 13 | **Clarification has no follow-up.** The spec asks a question but has no way to answer it. | `parent_query_id` links the reply to the first question. |
| 14 | **Demo data gets old.** "Last month" would soon return nothing. | Each connection can have a fixed "today". For the demo it is 2026-12-31. |

## 3. Architecture

One backend, split into modules. No microservices, queue or Redis until something needs them.

```mermaid
flowchart LR
  UI[React app] -->|/api/v1| API[FastAPI routes]
  API --> AUTH[Auth and workspaces]
  API --> ASK[Ask service]
  API --> EVAL[Evaluation]
  EVAL --> ASK
  ASK --> SCHEMA[Schema service]
  ASK --> LLM[LLM adapter]
  ASK --> VAL[SQL validator]
  ASK --> EXEC[Query executor]
  ASK --> ANS[Answers and charts]
  LLM --> P[Claude / Gemini / OpenAI-compatible]
  AUTH --> APPDB[(App database)]
  ASK --> APPDB
  EXEC -->|read-only role| DATA[(Analytics database)]
  SCHEMA -->|read-only role| DATA
```

- The validator is a pure function: SQL and schema in, decision out. No network and no model, so it is easy to attack in tests.
- The executor accepts only a `ValidatedQuery` object, and only the validator creates one. Raw model text does not fit.
- The benchmark uses the same Ask service as the product, so it tests the real path.

**Main choices**

| Choice | Why | Cost |
|---|---|---|
| `asyncpg` driver | Works on Windows. Refuses two statements in one query, which is a free extra defence | Less common than `psycopg` |
| Schema stored as one JSON document | Always read and replaced as a whole | Harder to query in SQL |
| Background tasks inside the API process | No extra service to run | A restart loses running work. On startup, such rows are marked failed |
| Workspace filter in code, plus database constraints | Simple to follow and test | Weaker than row-level security. See section 10 |

## 4. Folders

```
queryguard-ai/
  start.cmd, stop.cmd   Windows launcher
  docs/
  evaluation-results/   saved benchmark reports
  backend/
    migrations/
    app/
      main.py
      core/             settings, logging, errors, rate limits
      db/, models/      engines and 13 tables
      api/              shared pieces, health, dashboard
      auth/             accounts and sessions
      workspaces/
      connections/      encryption, host checks, login checks
      schema/           reading tables, choosing tables for a question
      sqlguard/         the SQL safety check
      llm/              Claude, Gemini and OpenAI-compatible adapters
      execution/        connection pools, limits, read-only runs
      queries/          prompt, engine, background runner, history
      answers/          computed facts, AI summary, number check, charts
      evaluation/       benchmark, scoring, reports
      devtools/         setup and demo data
      maintenance.py    deletes expired rows
    tests/
      unit/             no database
      integration/      real PostgreSQL
  frontend/
    src/
      api/, auth/, layout/, pages/
      query/            the answer view: trail, table, charts, SQL
      ui/               buttons, dialogs, panels
      index.css         every colour, light and dark
```

## 5. Data model

```mermaid
erDiagram
  users ||--o{ refresh_tokens : has
  users ||--o{ workspace_memberships : joins
  workspaces ||--o{ workspace_memberships : has
  workspaces ||--o{ database_connections : owns
  database_connections ||--o{ schema_snapshots : has
  workspaces ||--o{ queries : owns
  database_connections |o--o{ queries : "asked on"
  queries |o--o{ queries : "follow-up of"
  queries ||--o| query_results : "rows, until expiry"
  database_connections ||--o{ saved_queries : has
  evaluation_runs ||--o{ evaluation_results : has
  workspaces |o--o{ audit_events : logs
```

- **Workspaces are kept apart by the database too.** A query stores both `workspace_id` and `connection_id`, and the foreign key covers the pair. Linking to another workspace's connection fails, even if our code has a bug.
- **Results sit in their own table with a required expiry date.** History can stay while the rows go.
- **Audit events are add-only.** The API's role cannot update or delete them.
- **In benchmark tables, `NULL` means "not measured".** It is never shown as zero.

## 6. Security

| Threat | Defence | Phase |
|---|---|---|
| Model writes harmful SQL | Validator, then read-only transaction, then a role with no write grants | 4, 6, done |
| Text in a database row gives the model orders | Data is marked as data in the prompt. More important: the model has no tools and its SQL is always checked, so a trick can spoil an answer but not gain access | 5, 7, done |
| Harmful table or column comments | Same as above, plus length limits | 3, 5, done |
| Heavy queries | Cost check, 15 s timeout, row and size limits, small pool, rate limits | 4, 6, done |
| Seeing another workspace's data | Filter on every query, constraints in the database, tests for each endpoint | 2, done |
| Scanning our network through connections | Host checks (weak spot 2) | 2, done |
| Stolen database passwords | Encrypted, with key rotation. Never returned or logged | 2, done |
| Stolen login token | Short access token kept in memory. Refresh token in an `HttpOnly` cookie, changed on each use. Reusing an old one ends the session | 2, done |
| Secrets in logs or errors | Redaction, and errors that never repeat input | 1, done |
| Script injection through results | React escapes text. Charts get checked numbers, never HTML | 7, done |

## 7. From question to SQL

```mermaid
sequenceDiagram
  participant U as User
  participant A as Ask service
  participant S as Schema service
  participant L as LLM
  participant V as Validator
  U->>A: question
  A-->>U: 202 and query ID
  A->>S: tables that fit the question
  S-->>A: small schema with keys and comments
  A->>L: question + schema, fixed JSON reply
  alt unclear or not answerable
    L-->>U: a question back, or a clear "cannot answer"
  else SQL
    L-->>V: SQL
    V-->>A: approved, or a list of problems
  end
```

- **Choosing tables:** keyword scoring on names and comments, plus tables linked by foreign keys. No vector database. A small schema is sent whole. We add embeddings only if the benchmark shows that this misses tables.
- **Follow-ups:** the earlier questions and the last SQL are sent again as a conversation. Result rows are not.
- **Reply format:** SQL, explanation, tables, assumptions, and whether to ask back. A reply that does not fit the format is an error.
- **Retries:** one for a mistake such as an unknown column. None for an unsafe statement. Two for network errors. One time limit covers everything.

## 8. Validation and execution

```mermaid
flowchart TD
  A[SQL text] --> B{Parses as exactly one statement?}
  B -->|no| X[Rejected with a clear reason]
  B -->|yes| C{Only allowed node types, everywhere in the tree?}
  C -->|no| X
  C -->|yes| D{Only allowed functions?}
  D -->|no| X
  D -->|yes| E{Tables and columns exist and are permitted?}
  E -->|no| X
  E -->|yes| F{Joins, depth and length within limits?}
  F -->|no| X
  F -->|yes| G[Add row limit, write SQL back out from the tree]
  G --> H[READ ONLY transaction with timeout]
  H --> I{EXPLAIN cost acceptable?}
  I -->|no| X
  I -->|yes| J[Fetch up to limit + 1 rows]
  J --> K[Result, marked if cut off]
```

- `sqlguard/reading.py` turns the SQL that ran into plain words, one clause at a time. The parts must add up to exactly the same query, or nothing is shown. An expression it does not know gets a vague wording, never a guess.
- We run the SQL that we write back out from the tree, not the model's text. What we checked is what runs.
- Fetching one extra row tells us for certain whether the result was cut off.

## 9. Plan

| Phase | Result | Done when |
|---|---|---|
| **1. Foundation** | Repo, database, demo data, health checks | **Done** |
| **2. Accounts and connections** | Login, workspaces, encrypted connections, host checks | **Done** |
| **3. Schema discovery** | Snapshots, refresh, table selection | **Done** |
| **4. SQL validator *(was 5)*** | `sqlguard` module | **Done** |
| **5. LLM layer *(was 4)*** | Three adapters, prompts, clarification | **Done** |
| **6. Execution** | Read-only runner with cost check | **Done** |
| **7. Answers and charts** | Checked explanations, chart choice | **Done** |
| **8. History, saved queries, audit** | Endpoints and expiry job | **Done** |
| **9. UI polish** | Final design, dashboard, dark mode | **Done** |
| **10. Benchmark** | 68 questions, 90 SQL samples, report | **Built.** No real AI model has been scored yet |
| **11. Hardening** | Load and security tests, docs | **Done** |
| **12. Final review** | The 20 points below | **Done, with 2 open** |

### Final review

| # | Point from the spec | Result |
|---|---|---|
| 1-3 | Register, enter a workspace, connect PostgreSQL | Works |
| 4 | Discover the schema | Works, tested on PostgreSQL 16 and 18 |
| 5 | Ask in plain English | Works |
| 6 | **The AI writes SQL that fits the schema** | **Open.** The adapters follow the documented formats, but no real provider was called |
| 7-8 | Reject unsafe SQL, database is read-only | Works, tested |
| 9-13 | Run, show, explain, chart, inspect | Works |
| 14-15 | History and saved queries | Works |
| 16 | Workspace isolation | Tested for every endpoint that takes an ID |
| 17 | **Benchmark runs** | **Half open.** The safety part has real scores. The AI part needs a provider |
| 18 | Security tests | Pass |
| 19 | Starts by the instructions | Works |
| 20 | No fake features | Every control does something real |

A load test with 64 questions at once found a real fault: requests blocked each other and all failed. It is fixed, and a test covers it.

## 10. What will still be risky

- A customer may connect a role that can write. We warn and use read-only transactions, but their grants are the real wall.
- TLS to public databases is encrypted, but we do not check the certificate. Someone who controls the network path could pose as the database.
- SQL can be valid and still answer the wrong question. We show the SQL and assumptions, and measure how often it happens.
- Workspace filtering depends on our code. The constraints stop bad links, not a forgotten filter. Row-level security is the next step before real customers.
- The number check catches invented numbers, not wrong reasoning about real ones.
- Anyone who has both the server and the encryption key can read saved passwords. A real deployment should keep the key in a secret manager.
- Before going live: HTTPS, a reverse proxy, limits on outgoing traffic, backups, and a review by someone else.

## 11. Cost

Each question makes two model calls. My estimate is about 4,500 tokens in and 700 out. Phase 10 will measure the real numbers.

| Option | One question | 60-question benchmark | Notes |
|---|---|---|---|
| Claude Haiku 5.5 | about $0.0008 | about $0.05 | $0.10 in and $0.50 out per million tokens, for prompts up to 100K |
| Gemini Flash, free tier | $0 | $0 | Google uses free-tier content to improve its products. Demo data only |
| Groq, free tier | $0 | $0 | OpenAI-compatible. Daily limits change often, so check your console |
| Ollama on your laptop | $0 | $0 | OpenAI-compatible and private. Slow without a GPU |

Prices were checked on 25 December 2026. Free tiers can end at any time, so nothing depends on one. PostgreSQL runs locally for free.

Suggested: develop with a free tier, use Haiku for the demo, and compare all of them in the benchmark.
