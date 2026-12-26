# Troubleshooting

**"No PostgreSQL at 127.0.0.1:5433"**
The server is not running, or it uses another port. On Windows, run `start.cmd`. With Docker, run `docker compose up -d --wait` from the repo root. If you use your own PostgreSQL, check `DB_PORT` in `.env`.

**Wrong password**
The database keeps the first password it was started with. If you made a new `.env` later, they no longer match. To start over without Docker, run `stop.cmd`, delete `.local/pgdata`, and run `start.cmd`. With Docker, run `docker compose down -v` from the repo root, then `docker compose up -d --wait`, then setup again. This deletes all local QueryGuard data.

**"Field required" when the API starts**
A setting is missing from `.env`. This is normal after an update. Run `uv run python -m app.devtools.init_env`.

**Status page says migrations are outdated**
Run `uv run alembic upgrade head` from `backend/`.

**Status page says the API is not answering**
Start the API on port 8000. The page checks again every 5 seconds.

**"Connections to this host are not allowed"**
The host is on a private network. For local work, set `ALLOW_PRIVATE_DB_HOSTS=true` in `.env` and restart the API. Never do this on a public server.

**"This login has admin rights, so we will not use it"**
Create a role that can only read. Run this on your database as an admin, with your own names:

```sql
CREATE ROLE queryguard_reader LOGIN PASSWORD 'choose-a-long-password';
GRANT CONNECT ON DATABASE your_database TO queryguard_reader;
GRANT USAGE ON SCHEMA public TO queryguard_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO queryguard_reader;
```

**"Too many attempts"**
Wait 15 minutes for sign-in, 10 minutes for connection tests, or an hour for sign-up.

**"No AI provider is set up yet"**
See [AI_SETUP.md](AI_SETUP.md). After you change `.env`, close the API window and run `start.cmd` again.

**"The AI provider took too long"**
A local model on a laptop can need minutes. Set `LLM_TIMEOUT_SECONDS=600` or use a smaller model.

**"This query would be too heavy"**
PostgreSQL guessed that the query is very expensive, so it never started. Ask for a shorter period. For a big database you can raise `MAX_PLAN_COST`.

**A question is stuck after a restart**
It is marked as failed when the API starts. Ask it again.

**Port 5173 or 8000 is in use**
Stop the other program. The frontend refuses to pick a random port, because the API allows only `http://localhost:5173`.

**An error shows a `request_id`**
Search for that ID in the API log. The full error is there.
