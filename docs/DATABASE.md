# Database guide

One PostgreSQL server holds two databases. No role can use both.

## Roles

| Role | Database | Can do | Used by |
|---|---|---|---|
| `queryguard_owner` | `queryguard` | Create and change tables | Migrations only |
| `queryguard_app` | `queryguard` | Read and write rows. Cannot change tables, or edit audit events | The API |
| `queryguard_demo_owner` | `queryguard_demo` | Own and reload the demo data | Seed script only |
| `queryguard_readonly` | `queryguard_demo` | `SELECT` in schema `shop` | The API, to run AI-written SQL |

The API never gets the admin or owner passwords. If it is hacked, the attacker still cannot drop tables or edit the audit log.

### "Read-only" needs more than SELECT

A PostgreSQL role with only `SELECT` can still do harm:

- It can turn off `default_transaction_read_only` for itself. So that setting is a guardrail, not a wall.
- With it off, `lo_from_bytea()` writes data to disk, even without a single table grant. I confirmed this on a default PostgreSQL 16.
- `pg_sleep()` and advisory locks can hold a connection open.

So setup also removes the right to call those functions. `tests/integration/test_roles.py` turns read-only mode off first, then proves that writes still fail.

This hardening applies to the demo database only. We cannot do it on a customer's server. See "Weak spots" in [DESIGN.md](DESIGN.md).

### Hosted databases

Neon and similar services give you an admin that is not a superuser. Setup notices this and works anyway, but it cannot remove those functions or set `temp_file_limit`. The other layers stay: the safety check refuses those functions, and PostgreSQL 16 refuses large-object writes inside our read-only transactions. I tested both.

## App tables

| Table | Holds |
|---|---|
| `users`, `refresh_tokens` | Accounts and login sessions |
| `workspaces`, `workspace_memberships` | Teams and roles |
| `database_connections`, `schema_snapshots` | Saved connections, their rules, and the tables we found |
| `queries`, `query_results`, `saved_queries` | History, short-lived rows, saved SQL |
| `evaluation_runs`, `evaluation_results` | Benchmark scores |
| `audit_events` | Who did what. Add-only for the API |
| `rate_limits` | Attempt counters. Keys are hashed |

The diagram is in [DESIGN.md](DESIGN.md).

## Demo data

A made-up shop, always generated the same way:

- 2,000 customers, 120 products, 12,000 orders, 25,368 order items, 12,444 payments.
- Orders run from 2025-01-01 to 2026-12-31. "Today" for this data is always 2026-12-31.
- Sales grow each year and peak in November and December.
- Revenue normally leaves out cancelled and returned orders. The table comments say so, and the AI will read them.

A test pins the dataset's hash. If you change the generator, that test fails, because old benchmark scores no longer apply.

## Without Docker

`uv run python -m app.devtools.local_postgres start` runs a private server from the PostgreSQL programs you already have. Its data is in `.local/pgdata` and it uses port 5433. Your normal PostgreSQL keeps running and is not changed.

You can also use your normal server. Edit `.env`: set `DB_PORT` (usually `5432`) and `POSTGRES_PASSWORD` (your admin password), then run setup.

Running setup again is safe, but it reloads the demo data. Tests pass on PostgreSQL 16 and 18.
