import base64
import uuid

import pytest
from pydantic import SecretStr

from app.connections.crypto import CredentialVault, DecryptionError
from app.models import DatabaseConnection


def key(letter: str) -> str:
    return base64.urlsafe_b64encode(letter.encode() * 32).decode()


def row(password: str = "s3cret", vault: CredentialVault | None = None) -> DatabaseConnection:
    connection = DatabaseConnection(
        id=uuid.uuid4(), workspace_id=uuid.uuid4(), host="db", port=5432, username="reader"
    )
    vault = vault or CredentialVault(key("a"))
    connection.encrypted_password = vault.encrypt(connection, SecretStr(password))
    return connection


def test_round_trip_and_nothing_readable_is_stored() -> None:
    connection = row("pässwörd")
    assert "pässwörd".encode() not in (connection.encrypted_password or b"")
    assert CredentialVault(key("a")).decrypt(connection).get_secret_value() == "pässwörd"


def test_same_password_never_looks_the_same_twice() -> None:
    assert row().encrypted_password != row().encrypted_password


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("host", "evil.example.com"),
        ("port", 6666),
        ("username", "admin"),
        ("id", uuid.uuid4()),
        ("workspace_id", uuid.uuid4()),
    ],
)
def test_editing_the_row_makes_the_password_useless(field: str, value: object) -> None:
    connection = row()
    setattr(connection, field, value)
    with pytest.raises(DecryptionError):
        CredentialVault(key("a")).decrypt(connection)


def test_old_keys_still_read_and_new_key_writes() -> None:
    connection = row()
    both = CredentialVault(f"{key('b')},{key('a')}")
    connection.encrypted_password = both.encrypt(connection, both.decrypt(connection))
    assert CredentialVault(key("b")).decrypt(connection).get_secret_value() == "s3cret"
    with pytest.raises(DecryptionError):
        CredentialVault(key("a")).decrypt(connection)


@pytest.mark.parametrize("blob", [None, b"", b"short", b"x" * 60])
def test_damaged_values_fail_cleanly(blob: bytes | None) -> None:
    connection = row()
    connection.encrypted_password = blob
    with pytest.raises(DecryptionError):
        CredentialVault(key("a")).decrypt(connection)


@pytest.mark.parametrize("keys", ["", " , ", "not base64!", base64.b64encode(b"short").decode()])
def test_bad_keys_stop_startup(keys: str) -> None:
    with pytest.raises(ValueError, match="CREDENTIAL_KEYS"):
        CredentialVault(keys)
