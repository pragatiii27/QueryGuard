"""Workspaces and database connections through the real API and PostgreSQL."""

import asyncio
import uuid
from typing import Any

import asyncpg
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.connections.crypto import CredentialVault
from app.connections.errors import ConnectionProblem
from app.connections.hosts import Target
from app.connections.probe import Login, open_connection
from app.core.config import APP_ROLE, OWNER_ROLE, READONLY_ROLE, AdminSettings
from app.db.session import create_databases
from app.devtools.provision import connect_admin
from app.devtools.rotate_credentials import rotate
from tests.conftest import Connect, Person, running_client, sign_up

pytestmark = pytest.mark.postgres


@pytest.fixture
def details(database: AdminSettings) -> dict[str, Any]:
    """A working connection: the read-only role on the demo database."""
    return {
        "name": f"Sales {uuid.uuid4().hex[:6]}",
        "host": database.db_host,
        "port": database.db_port,
        "database_name": database.demo_db_name,
        "username": READONLY_ROLE,
        "password": database.readonly_db_password.get_secret_value(),
    }


async def add(person: Person, details: dict[str, Any]) -> dict[str, Any]:
    response = await person.call("POST", "/connections", json=details)
    assert response.status_code == 201, response.text
    return response.json()


async def test_new_workspace_comes_with_a_working_demo(asha: Person) -> None:
    page = (await asha.call("GET", "/connections")).json()
    assert page["total"] == 1
    demo = page["items"][0]
    assert demo["is_demo"]
    result = (await asha.call("POST", f"/connections/{demo['id']}/test")).json()
    assert result["problem"] is None
    assert result["connection"]["status"] == "ok"
    assert result["connection"]["last_checked_at"]
    assert result["connection"]["warnings"] == []


async def test_demo_can_be_deleted_and_added_again(asha: Person) -> None:
    demo = (await asha.call("GET", "/connections")).json()["items"][0]
    assert (await asha.call("POST", "/connections/demo")).status_code == 409
    assert (await asha.call("DELETE", f"/connections/{demo['id']}")).status_code == 204
    assert (await asha.call("POST", "/connections/demo")).status_code == 201


async def test_add_view_test_and_delete(asha: Person, details: dict[str, Any]) -> None:
    created = await add(asha, details)
    path = f"/connections/{created['id']}"
    assert created["status"] == "ok"
    assert (await asha.call("GET", path)).json() == created
    assert (await asha.call("POST", f"{path}/test")).json()["problem"] is None
    assert (await asha.call("DELETE", path)).status_code == 204
    assert (await asha.call("GET", path)).status_code == 404


async def test_password_is_encrypted_and_never_returned(
    asha: Person, details: dict[str, Any], connect: Connect, database: AdminSettings
) -> None:
    created = await add(asha, details)
    for response in (
        await asha.call("GET", "/connections"),
        await asha.call("GET", f"/connections/{created['id']}"),
        await asha.call("POST", f"/connections/{created['id']}/test"),
    ):
        assert details["password"] not in response.text
        assert "password" not in response.text
    conn = await connect(APP_ROLE, database.app_db_name)
    stored = await conn.fetchval(
        "SELECT encrypted_password FROM database_connections WHERE id = $1",
        uuid.UUID(created["id"]),
    )
    await conn.close()
    assert stored
    assert details["password"].encode() not in stored


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"password": "wrong"}, "login_failed"),
        ({"database_name": "missing"}, "database_not_found"),
        ({"port": 1}, "unreachable"),
        ({"host": "no-such-host.invalid"}, "host_not_found"),
        ({"host": "169.254.169.254"}, "host_not_allowed"),
    ],
)
async def test_failures_are_clear_and_nothing_is_saved(
    asha: Person, details: dict[str, Any], change: dict[str, Any], code: str
) -> None:
    response = await asha.call("POST", "/connections", json={**details, **change})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert (await asha.call("GET", "/connections")).json()["total"] == 1


@pytest.mark.parametrize(
    "change",
    [
        {"host": "/var/run/postgresql"},
        {"host": "a.com,b.com"},
        {"host": "user:pw@a.com/db?x=1"},
        {"host": "a b"},
        {"port": 0},
        {"port": 70000},
        {"username": "a\0b"},
        {"password": "a\0b"},
        {"database_name": ""},
    ],
)
async def test_odd_input_is_refused(
    asha: Person, details: dict[str, Any], change: dict[str, Any]
) -> None:
    response = await asha.call("POST", "/connections", json={**details, **change})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_admin_login_is_refused(
    asha: Person, details: dict[str, Any], database: AdminSettings
) -> None:
    admin = {
        "username": database.postgres_user,
        "password": database.postgres_password.get_secret_value(),
    }
    response = await asha.call("POST", "/connections", json={**details, **admin})
    assert response.json()["error"]["code"] == "role_too_powerful"


@pytest.mark.parametrize("grant", ["CREATEROLE", "pg_execute_server_program"])
async def test_hidden_admin_rights_are_found(
    asha: Person, details: dict[str, Any], database: AdminSettings, grant: str
) -> None:
    role = f"qg_test_{uuid.uuid4().hex[:8]}"
    admin = await connect_admin(database, database.demo_db_name)
    try:
        await admin.execute(f"CREATE ROLE {role} LOGIN PASSWORD 'temporary-password'")
        await admin.execute(f"GRANT CONNECT ON DATABASE {database.demo_db_name} TO {role}")
        await admin.execute(
            f"ALTER ROLE {role} CREATEROLE" if grant == "CREATEROLE" else f"GRANT {grant} TO {role}"
        )
        login = {"username": role, "password": "temporary-password"}
        response = await asha.call("POST", "/connections", json={**details, **login})
        assert response.json()["error"]["code"] == "role_too_powerful"
    finally:
        await admin.execute(f"DROP OWNED BY {role}")
        await admin.execute(f"DROP ROLE {role}")
        await admin.close()


async def test_login_that_can_write_gets_a_warning(
    asha: Person, details: dict[str, Any], database: AdminSettings
) -> None:
    owner = {
        "database_name": database.app_db_name,
        "username": OWNER_ROLE,
        "password": database.owner_db_password.get_secret_value(),
    }
    created = await add(asha, {**details, **owner})
    codes = {warning["code"] for warning in created["warnings"]}
    assert codes == {"can_write_tables", "can_create_objects"}


async def test_private_hosts_are_refused_unless_allowed(
    database: AdminSettings, details: dict[str, Any]
) -> None:
    strict = database.model_copy(update={"allow_private_db_hosts": False})
    async with running_client(strict) as client:
        person = await sign_up(client)
        for host in ("127.0.0.1", "localhost", "10.0.0.1"):
            response = await person.call("POST", "/connections", json={**details, "host": host})
            assert response.json()["error"]["code"] == "host_not_allowed"
        # The demo is ours, so the rule for users' hosts does not apply to it.
        demo = (await person.call("GET", "/connections")).json()["items"][0]
        result = await person.call("POST", f"/connections/{demo['id']}/test")
        assert result.json()["problem"] is None


async def test_public_hosts_must_offer_encryption(database: AdminSettings) -> None:
    """The local server has no TLS, so pretending it is public must fail."""
    login = Login(
        target=Target("db.example.com", database.db_host, is_public=True),
        port=database.db_port,
        database=database.demo_db_name,
        username=READONLY_ROLE,
        password=database.readonly_db_password,
    )
    with pytest.raises(ConnectionProblem) as error:
        await open_connection(login)
    assert error.value.code == "tls_required"


async def test_edited_host_does_not_receive_the_password(
    asha: Person, details: dict[str, Any], connect: Connect, database: AdminSettings
) -> None:
    """Someone changes the host in our database, hoping we send the password there."""
    created = await add(asha, details)
    caught: list[bytes] = []

    async def listen(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        caught.append(await reader.read(100))
        writer.close()

    server = await asyncio.start_server(listen, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    conn = await connect(APP_ROLE, database.app_db_name)
    await conn.execute(
        "UPDATE database_connections SET port = $1 WHERE id = $2", port, uuid.UUID(created["id"])
    )
    await conn.close()
    result = (await asha.call("POST", f"/connections/{created['id']}/test")).json()
    server.close()
    assert result["problem"]["code"] == "credentials_unreadable"
    assert result["connection"]["status"] == "failed"
    assert caught == []


async def test_names_are_unique_inside_a_workspace(
    asha: Person, ben: Person, details: dict[str, Any]
) -> None:
    await add(asha, details)
    assert (await asha.call("POST", "/connections", json=details)).status_code == 409
    await add(ben, details)


async def test_too_many_tests_are_stopped(asha: Person) -> None:
    demo = (await asha.call("GET", "/connections")).json()["items"][0]
    codes = [
        (await asha.call("POST", f"/connections/{demo['id']}/test")).status_code for _ in range(21)
    ]
    assert codes == [200] * 20 + [429]


# Every endpoint that takes a connection. Add new ones here.
ENDPOINTS = [("GET", ""), ("POST", "/test"), ("DELETE", "")]


@pytest.mark.parametrize(("method", "suffix"), ENDPOINTS)
async def test_other_workspaces_are_out_of_reach(
    asha: Person, ben: Person, method: str, suffix: str
) -> None:
    demo = (await asha.call("GET", "/connections")).json()["items"][0]
    path = f"/connections/{demo['id']}{suffix}"
    # Ben uses his own workspace and guesses Asha's connection ID.
    assert (await ben.call(method, path)).status_code == 404
    # Ben claims to be in Asha's workspace.
    ben.workspace = asha.workspace
    response = await ben.call(method, path)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "workspace_not_found"
    assert (await asha.call("GET", f"/connections/{demo['id']}")).status_code == 200


async def test_workspace_list_shows_only_mine(asha: Person, ben: Person) -> None:
    made = await asha.call("POST", "/workspaces", json={"name": "Second"})
    assert made.status_code == 201
    mine = (await asha.call("GET", "/workspaces")).json()
    assert {w["id"] for w in mine["items"]} == {asha.workspace, made.json()["id"]}
    page = (await asha.call("GET", "/workspaces?limit=1&offset=1")).json()
    assert (len(page["items"]), page["total"]) == (1, 2)
    assert (await ben.call("GET", f"/workspaces/{asha.workspace}")).status_code == 404
    assert (await asha.call("GET", f"/workspaces/{asha.workspace}")).json()["role"] == "owner"


async def test_members_can_look_but_not_change(
    asha: Person, ben: Person, details: dict[str, Any], connect: Connect, database: AdminSettings
) -> None:
    conn: asyncpg.Connection = await connect(APP_ROLE, database.app_db_name)
    await conn.execute(
        "INSERT INTO workspace_memberships (workspace_id, user_id, role) "
        "SELECT $1, id, 'member' FROM users WHERE email = $2",
        uuid.UUID(asha.workspace),
        ben.email,
    )
    await conn.close()
    ben.workspace = asha.workspace
    demo = (await ben.call("GET", "/connections")).json()["items"][0]
    assert (await ben.call("POST", f"/connections/{demo['id']}/test")).status_code == 200
    assert (await ben.call("DELETE", f"/connections/{demo['id']}")).status_code == 403
    assert (await ben.call("POST", "/connections", json=details)).status_code == 403
    assert (await ben.call("POST", "/connections/demo")).status_code == 403


async def test_key_rotation(asha: Person, details: dict[str, Any], database: AdminSettings) -> None:
    created = await add(asha, details)
    old = database.credential_keys.get_secret_value()
    new = "A" * 43 + "="
    databases = create_databases(database)
    sessions: async_sessionmaker = databases.sessions
    try:
        done, _ = await rotate(sessions, CredentialVault(f"{new},{old}"))
        assert done >= 1
        only_new = database.model_copy(update={"credential_keys": SecretStr(new)})
        async with running_client(only_new) as client:
            person = Person(client, asha.email, asha.token, asha.workspace)
            result = await person.call("POST", f"/connections/{created['id']}/test")
            assert result.json()["problem"] is None
    finally:
        await rotate(sessions, CredentialVault(f"{old},{new}"))
        await databases.close()
