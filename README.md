# QueryGuard AI

Ask a PostgreSQL database in plain words. See the SQL, the checks it passed, and the answer.

![An answer in QueryGuard AI: four gates on top, then the result and a chart](docs/images/answer.png)

[![CI](https://github.com/pragatiii27/QueryGuard/actions/workflows/ci.yml/badge.svg)](https://github.com/pragatiii27/QueryGuard/actions/workflows/ci.yml)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/pragatiii27/QueryGuard)

Built with FastAPI, PostgreSQL, SQLGlot, React and TypeScript. It works with Gemini, Claude, and OpenAI-compatible providers such as a local Ollama.

## What it does

**Every question goes through four gates.** Write SQL, safety check, run, explain. Open a gate to see what really happened there.

![The safety check gate, open, with the five things it checked](docs/images/gates.png)

**Words and SQL point at each other.** Pick a part of the sentence, and its SQL lights up. The words are made from the SQL that ran, not by the AI. So they stay true even when the AI explains it wrong.

![A picked phrase next to its highlighted WHERE clause](docs/images/words.png)

**Unsafe SQL never reaches the database.** AI-written SQL is parsed, checked against an allowlist, written out again, cost-checked, and run read-only.

![A DELETE stopped at the safety check](docs/images/blocked.png)

**You can keep asking.** A follow-up such as "only the top 5" builds on the last answer. When a question is unclear, the app asks back.

**Numbers are checked.** If the AI's summary has a number that is not in the result, the app drops the summary and shows its own.

<details>
<summary>More screens: home, light theme, sign-up</summary>

![Home](docs/images/home.png)
![Light theme](docs/images/light.png)
![Create an account](docs/images/sign-in.png)

</details>

> **About the pictures:** the app, the SQL runs, the numbers and the charts are real, on a made-up demo shop. The AI's replies came from a small script, not from a real AI model.

## What is measured, and what is not

| | |
|---|---|
| Unsafe SQL samples stopped | 58 of 58 |
| Normal SQL samples stopped by mistake | 0 of 32 |
| How often a real AI model answers correctly | **Not measured yet** |

I wrote these samples myself, so a full score does not prove the check is perfect. A benchmark of 68 questions is ready for the last row. See [docs/EVALUATION.md](docs/EVALUATION.md).

## How it works

```mermaid
flowchart LR
  Q[Question] --> T[Pick tables]
  T --> L[AI writes SQL]
  L --> G{Safety check}
  G -->|unsafe| X[Blocked]
  G -->|safe| W[Rewrite with a row limit]
  W --> C{Cost check}
  C -->|too big| X
  C --> R[Read-only run]
  R --> F[Compute facts]
  F --> E[AI explains, numbers checked]
```

## Put it online

The hosted version runs on free plans: Render for the app and Neon for the database. [docs/DEPLOY.md](docs/DEPLOY.md) has every step.

## Start it

### Windows, one click

You need Node 22+ and PostgreSQL 16 or newer. Double-click `start.cmd`. It installs what is missing in this folder, creates a private database on port 5433, and opens http://localhost:5173. Your other PostgreSQL databases are not touched.

To stop, close the API and Web windows, then run `stop.cmd`.

### By hand

You need [uv](https://docs.astral.sh/uv/) and Node 22+. For the database, use Docker or a local PostgreSQL 16+. The commands are the same in PowerShell and bash.

```
cd backend
uv sync
uv run python -m app.devtools.init_env
uv run python -m app.devtools.local_postgres start
uv run python -m app.devtools.setup
uv run uvicorn app.main:create_app --factory --reload
```

With Docker, replace the `local_postgres` line with `docker compose --project-directory .. up -d --wait`.

In a second terminal:

```
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. Create an account, then set up an AI provider with [docs/AI_SETUP.md](docs/AI_SETUP.md). If something is wrong, http://localhost:5173/status shows which part. API docs are at http://localhost:8000/docs.

## Check it

From `backend/`:

```
uv run pytest                    # everything (PostgreSQL must be running)
uv run pytest -m "not postgres"  # unit tests only, no database
uv run ruff check .
uv run mypy
```

From `frontend/`:

```
npm test
npm run build
```

Tests marked `postgres` use a real server and their own `_test` databases. They never touch your development data. The frontend tests use a fake `fetch`.

## After an update

Close the API and Web windows and run `start.cmd` again. By hand, run `uv sync`, `init_env`, `setup` and `npm install`. `init_env` only adds settings that are missing. It never changes a value you already have.

## Database changes

From `backend/`:

```
uv run alembic revision --autogenerate -m "what changed"
uv run alembic upgrade head
uv run alembic downgrade -1
```

Always read a generated migration before you run it.

## Docs

- [Design](docs/DESIGN.md): architecture, security, workflows, plan, costs, and what I changed from the spec
- [AI setup](docs/AI_SETUP.md): Gemini, Ollama or Claude
- [Evaluation](docs/EVALUATION.md): how the benchmark works, and what has been measured
- [Security](docs/SECURITY.md): how sign-in and connections are protected, and what to do before going live
- [Database](docs/DATABASE.md): roles, tables, demo data, setup without Docker
- [Put it online](docs/DEPLOY.md): Render and Neon, step by step
- [Troubleshooting](docs/TROUBLESHOOTING.md)
