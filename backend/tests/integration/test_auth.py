"""Accounts and sessions through the real API and PostgreSQL."""

import asyncio
import uuid

import asyncpg
import pytest
from httpx import AsyncClient, Response

from app.core.config import APP_ROLE, AdminSettings
from tests.conftest import PASSWORD, Connect, Person, sign_up

pytestmark = pytest.mark.postgres


async def login(client: AsyncClient, email: str, password: str = PASSWORD) -> Response:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    client.cookies.clear()
    return response


async def refresh(client: AsyncClient, token: str, **headers: str) -> Response:
    response = await client.post(
        "/api/v1/auth/refresh", headers={"Cookie": f"qg_refresh={token}", **headers}
    )
    client.cookies.clear()
    return response


async def age_used_tokens(connect: Connect, database: AdminSettings) -> None:
    """Move past the short grace period without waiting for it."""
    conn = await connect(APP_ROLE, database.app_db_name)
    await conn.execute("UPDATE refresh_tokens SET used_at = used_at - interval '1 minute'")
    await conn.close()


async def test_register_login_and_profile(client: AsyncClient, asha: Person) -> None:
    me = await asha.call("GET", "/auth/me")
    assert me.json()["email"] == asha.email
    response = await login(client, asha.email.upper())
    assert response.status_code == 200
    changed = await asha.call("PATCH", "/auth/me", json={"display_name": "  Asha P  "})
    assert changed.json()["display_name"] == "Asha P"


async def test_no_response_contains_the_password_or_its_hash(
    client: AsyncClient, asha: Person
) -> None:
    for response in (await login(client, asha.email), await asha.call("GET", "/auth/me")):
        assert PASSWORD not in response.text
        assert "argon2" not in response.text


async def test_refresh_cookie_is_locked_down(client: AsyncClient, asha: Person) -> None:
    cookie = (await login(client, asha.email)).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/api/v1/auth" in cookie


async def test_cookie_needs_https_in_production(database: AdminSettings) -> None:
    from tests.conftest import running_client

    async with running_client(database.model_copy(update={"app_env": "production"})) as client:
        email = f"{uuid.uuid4().hex}@example.com"
        body = {"email": email, "password": PASSWORD, "display_name": "A"}
        response = await client.post("/api/v1/auth/register", json=body)
        assert "secure" in response.headers["set-cookie"].lower()
        assert (await client.get("/docs")).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"password": "too short"},
        {"password": "someone@example.com"},
        {"email": "not-an-email"},
        {"display_name": "   "},
    ],
)
async def test_bad_registrations_are_refused(client: AsyncClient, change: dict) -> None:
    body = {"email": "someone@example.com", "password": PASSWORD, "display_name": "A", **change}
    response = await client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 422


async def test_email_can_be_used_once(client: AsyncClient, asha: Person) -> None:
    body = {"email": asha.email.upper(), "password": PASSWORD, "display_name": "B"}
    response = await client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 409


async def test_wrong_password_and_unknown_email_look_the_same(
    client: AsyncClient, asha: Person
) -> None:
    wrong = await login(client, asha.email, "wrong password here")
    unknown = await login(client, f"{uuid.uuid4().hex}@example.com")
    assert wrong.status_code == unknown.status_code == 401
    for response in (wrong, unknown):
        assert response.json()["error"]["code"] == "login_failed"


async def test_password_guessing_is_stopped(client: AsyncClient, asha: Person) -> None:
    for _ in range(10):
        assert (await login(client, asha.email, "wrong password here")).status_code == 401
    blocked = await login(client, asha.email)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0


async def test_parallel_guesses_cannot_slip_past_the_limit(
    client: AsyncClient, asha: Person
) -> None:
    results = await asyncio.gather(*(login(client, asha.email, "wrong") for _ in range(15)))
    assert sorted(r.status_code for r in results) == [401] * 10 + [429] * 5


@pytest.mark.parametrize("path", ["/auth/me", "/workspaces", "/connections"])
async def test_signed_out_requests_are_refused(client: AsyncClient, path: str) -> None:
    for headers in ({}, {"Authorization": "Bearer nonsense"}):
        response = await client.get(
            f"/api/v1{path}", headers={"X-Workspace-Id": str(uuid.uuid4()), **headers}
        )
        assert response.status_code == 401


async def test_refresh_gives_a_new_token(client: AsyncClient, asha: Person) -> None:
    response = await refresh(client, asha.refresh_token)
    assert response.status_code == 200
    assert response.cookies["qg_refresh"] != asha.refresh_token


async def test_two_tabs_may_refresh_at_the_same_time(client: AsyncClient, asha: Person) -> None:
    results = await asyncio.gather(*(refresh(client, asha.refresh_token) for _ in range(3)))
    assert [r.status_code for r in results] == [200, 200, 200]


async def test_a_stolen_token_ends_the_whole_session(
    client: AsyncClient, asha: Person, connect: Connect, database: AdminSettings
) -> None:
    newer = (await refresh(client, asha.refresh_token)).cookies["qg_refresh"]
    await age_used_tokens(connect, database)
    assert (await refresh(client, asha.refresh_token)).status_code == 401
    assert (await refresh(client, newer)).status_code == 401


async def test_logout_ends_the_session(client: AsyncClient, asha: Person) -> None:
    cookie = {"Cookie": f"qg_refresh={asha.refresh_token}"}
    assert (await client.post("/api/v1/auth/logout", headers=cookie)).status_code == 204
    assert (await refresh(client, asha.refresh_token)).status_code == 401


async def test_another_website_cannot_use_the_cookie(client: AsyncClient, asha: Person) -> None:
    response = await refresh(client, asha.refresh_token, Origin="http://evil.test")
    assert response.status_code == 403


async def test_changing_the_password_signs_out_other_browsers(
    client: AsyncClient, asha: Person
) -> None:
    body = {"current_password": "wrong", "new_password": "a brand new password"}
    assert (await asha.call("POST", "/auth/change-password", json=body)).status_code == 400
    body["current_password"] = PASSWORD
    changed = await asha.call("POST", "/auth/change-password", json=body)
    client.cookies.clear()
    assert changed.status_code == 200
    assert (await refresh(client, asha.refresh_token)).status_code == 401
    assert (await refresh(client, changed.cookies["qg_refresh"])).status_code == 200
    assert (await login(client, asha.email)).status_code == 401
    assert (await login(client, asha.email, "a brand new password")).status_code == 200


async def test_disabled_account_stops_working_at_once(
    client: AsyncClient, connect: Connect, database: AdminSettings
) -> None:
    person = await sign_up(client)
    conn: asyncpg.Connection = await connect(APP_ROLE, database.app_db_name)
    await conn.execute("UPDATE users SET is_active = false WHERE email = $1", person.email)
    await conn.close()
    assert (await person.call("GET", "/auth/me")).status_code == 401
    assert (await refresh(client, person.refresh_token)).status_code == 401
    assert (await login(client, person.email)).status_code == 401


async def test_secrets_never_reach_the_database_or_audit_log(
    client: AsyncClient, asha: Person, connect: Connect, database: AdminSettings
) -> None:
    await login(client, asha.email, "my wrong secret guess")
    conn: asyncpg.Connection = await connect(APP_ROLE, database.app_db_name)
    actions = await conn.fetch(
        "SELECT action, outcome, row_to_json(a)::text AS body FROM audit_events a "
        "WHERE user_id = (SELECT id FROM users WHERE email = $1)",
        asha.email,
    )
    stored = await conn.fetchval(
        "SELECT count(*) FROM refresh_tokens WHERE token_hash = $1", asha.refresh_token
    )
    await conn.close()
    assert {("auth.register", "success"), ("auth.login", "failure")} <= {
        (row["action"], row["outcome"]) for row in actions
    }
    assert not any("secret guess" in row["body"] for row in actions)
    assert stored == 0
