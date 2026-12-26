# Security

What protects sign-in and connections today, and what it does not cover.

## Sign-in

- **Passwords** need 12 characters or more. They are hashed with Argon2id.
- **Access token:** a JWT that lasts 15 minutes. The browser keeps it in memory only.
- **Refresh token:** a random string in a cookie that page scripts cannot read. The database stores only its hash. It works once, then it is replaced. A session ends after 14 days.
- **Stolen token:** if an old refresh token comes back more than 10 seconds after use, someone copied it. The whole session ends. The 10 seconds let two tabs refresh together.
- **Guessing:** 10 tries per email and address in 15 minutes, plus wider limits per address and per email.
- **Same answer** for a wrong password, an unknown email and a disabled account.

## Workspaces

The browser sends `X-Workspace-Id`. That is only a request. The API checks membership every time, and every query filters on the workspace. "Not yours" and "does not exist" give the same answer.

| | Owner, admin | Member |
|---|---|---|
| See and test connections | Yes | Yes |
| Add and delete connections | Yes | No |

## Connections

1. **The host is checked.** We look up the name, refuse private and cloud-metadata addresses, and connect to the exact address we checked. A second lookup could give a different answer.
2. **The login is checked.** Superusers, and roles that could become one, are refused. Roles that can write get a warning.
3. **The password is encrypted** with AES-256-GCM. It is tied to its workspace, connection, host, port and username. If someone edits the host in our database, the password cannot be decrypted, so it is never sent to their server.
4. **Public databases must use TLS.**
5. **Error messages are ours.** The server's own message is never shown.

### Change the encryption key

1. Put a new key in front: `CREDENTIAL_KEYS=new,old`
2. Restart the API.
3. Run `uv run python -m app.devtools.rotate_credentials`
4. Remove the old key and restart again.

## Questions and SQL

Nothing the AI writes is trusted. A query has to get past all of these:

1. **Safety check** (`app/sqlguard`). It reads the SQL into a tree and allows only listed features, functions, types, tables and columns. Everything else is refused, including things we did not think of.
2. **Rewrite.** We run SQL written back out from the checked tree, never the AI's own text. It always has a row limit.
3. **Cost check.** PostgreSQL estimates the work first. Very expensive queries never start.
4. **Read-only transaction**, a time limit, and limits on rows and size.
5. **Database rights.** The demo login can only read. For customer databases, this depends on the login they give us.

The AI also gets one chance to fix an honest mistake, such as a wrong column name. It never gets a second try for something unsafe.

**Text inside your data can try to give the AI orders.** We mark data as data. More important, the AI has no tools, so the worst it can do is write a bad summary. Every number in a summary must exist in the result, or we drop the text.

**What leaves your computer:** table names, column names, comments and the question go to the AI provider. Result rows go too, but only when that is switched on for the database. It is off for every database except the demo. With Ollama nothing leaves your computer.

**Result rows** are deleted after 7 days. The question and the SQL stay in the history.

## Known limits

- After sign-out, an access token that was already copied still works for up to 15 minutes. A disabled account stops at once.
- Sign-up tells you if an email already has an account. Fixing that needs email verification.
- TLS certificates of customer databases are not checked.
- There is no password reset, email verification or two-factor sign-in.
- The number check finds invented numbers. It cannot tell if true numbers are used to say something wrong.
- SQL can be safe and still answer the wrong question. Read the assumptions and the SQL.
- Our attack list is one we wrote and then built against. A score of 100% on it does not prove the check is perfect.
- Everyone in a workspace sees its whole query history.
- Run one API process only. Background work lives inside it, and a restart marks unfinished questions as failed.

## Before going live

- Set `APP_ENV=production`, `ALLOW_PRIVATE_DB_HOSTS=false`, and `CORS_ORIGINS` to your real address.
- Use HTTPS. The cookie needs it.
- Behind a proxy, run uvicorn with `--proxy-headers` and `--forwarded-allow-ips` set to the proxy only. Otherwise all users share one rate limit. The Render setup trusts every address, because Render does not list its proxies. There, someone can fake their address to get around the sign-up limit.
- Keep `JWT_SECRET` and `CREDENTIAL_KEYS` in a secret manager, away from database backups.
- Set `ALLOW_UI_EVALUATIONS=false`, or any user can spend your AI budget.
- Also block private addresses in the firewall, in case our own check has a bug.
