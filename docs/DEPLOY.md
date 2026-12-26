# Put it online

You need three free accounts. Neon holds the database, Render runs the app, and Google AI Studio gives a Gemini key. Type passwords and keys only on these websites, never in this repo.

## 1. Database on Neon

1. Make a project at [neon.com](https://neon.com). Pick PostgreSQL 16 or newer, and a region near your Render region.
2. Open **Connect** and turn **Connection pooling** off. Setup needs the direct address.
3. Keep the page open. The connection string looks like this:

```
postgresql://POSTGRES_USER:POSTGRES_PASSWORD@DB_HOST/POSTGRES_DB?sslmode=require
```

## 2. App on Render

1. In [Render](https://dashboard.render.com), choose **New**, then **Blueprint**, and pick this repo. Render reads `render.yaml`.
2. Fill in what it asks for:

| Name | Value |
|---|---|
| `DB_HOST`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | The parts of the Neon connection string |
| `LLM_PROVIDER` | `gemini` |
| `LLM_MODEL` | See [AI_SETUP.md](AI_SETUP.md) |
| `LLM_API_KEY` | Your key |

3. Start it. The first start makes the roles, tables and demo data.
4. Open the address that Render shows, create an account, and ask something.

Render makes up the other secrets and keeps them. Do not delete `CREDENTIAL_KEYS`: without it, saved database passwords cannot be read.

## What is different

- **It sleeps.** Render stops a free app when nobody uses it. The next visit then waits about a minute.
- **Two extra locks are off,** because Neon gives no superuser. See "Hosted databases" in [DATABASE.md](DATABASE.md).
- **Everyone shares your AI key.** Anyone can sign up and use up your daily limit. Use a free-tier key without billing.
- **Free-tier Gemini text can be used by Google.** Tell visitors not to connect private data.
- The website and the API share one address. The API process does not hold the admin and owner passwords, but the start script does.

## If it does not start

Open **Logs** in Render.

| Message | What to do |
|---|---|
| `PostgreSQL refused the login` | Copy the user and password from Neon again |
| `No PostgreSQL at ...` | Check `DB_HOST`. It must not contain `-pooler` or a port |
| `CREDENTIAL_KEYS must hold ...` | Run `uv run python -m app.devtools.init_env` on your computer and use a key from that new `.env` |
