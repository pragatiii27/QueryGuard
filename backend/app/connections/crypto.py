"""Encrypt saved database passwords with AES-256-GCM."""

import base64
import binascii
import hashlib
import os
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from app.core.config import Settings
from app.models import DatabaseConnection

_KEY_ID_LENGTH = 4
_NONCE_LENGTH = 12


class DecryptionError(Exception):
    """The key is missing, or the stored row was changed."""


def _context(connection: DatabaseConnection) -> bytes:
    """Ties a password to its own row.

    Without this, someone who can edit the table could copy a password into another row, or
    change the host, and have us send the password to a server of theirs.
    """
    parts = (
        str(uuid.UUID(str(connection.workspace_id))),
        str(uuid.UUID(str(connection.id))),
        connection.host,
        str(connection.port),
        connection.username,
    )
    return "\n".join(parts).encode()


class CredentialVault:
    def __init__(self, encoded_keys: str) -> None:
        self._ciphers: dict[bytes, AESGCM] = {}
        for encoded in filter(None, (part.strip() for part in encoded_keys.split(","))):
            try:
                key = base64.b64decode(encoded, altchars=b"-_", validate=True)
            except binascii.Error:
                key = b""
            if len(key) != 32:
                raise ValueError("CREDENTIAL_KEYS must hold base64 keys of 32 bytes each")
            self._ciphers[hashlib.sha256(key).digest()[:_KEY_ID_LENGTH]] = AESGCM(key)
        if not self._ciphers:
            raise ValueError("CREDENTIAL_KEYS is empty")
        # The first key encrypts. The others only decrypt older passwords.
        self._current = next(iter(self._ciphers))

    @classmethod
    def from_settings(cls, settings: Settings) -> "CredentialVault":
        return cls(settings.credential_keys.get_secret_value())

    def encrypt(self, connection: DatabaseConnection, password: SecretStr) -> bytes:
        nonce = os.urandom(_NONCE_LENGTH)
        sealed = self._ciphers[self._current].encrypt(
            nonce, password.get_secret_value().encode(), _context(connection)
        )
        return self._current + nonce + sealed

    def decrypt(self, connection: DatabaseConnection) -> SecretStr:
        blob = connection.encrypted_password or b""
        cipher = self._ciphers.get(blob[:_KEY_ID_LENGTH])
        nonce = blob[_KEY_ID_LENGTH : _KEY_ID_LENGTH + _NONCE_LENGTH]
        if cipher is None or len(nonce) != _NONCE_LENGTH:
            raise DecryptionError
        try:
            plain = cipher.decrypt(
                nonce, blob[_KEY_ID_LENGTH + _NONCE_LENGTH :], _context(connection)
            )
        except InvalidTag:
            raise DecryptionError from None
        return SecretStr(plain.decode())
