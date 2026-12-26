import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.auth.passwords import hash_password, verify_password
from app.auth.tokens import create_access_token, read_access_token
from app.core.config import Settings

SECRET = "k" * 64
SETTINGS = Settings(
    _env_file=None,
    app_db_password="a" * 24,
    readonly_db_password="b" * 24,
    jwt_secret=SECRET,
    credential_keys="d" * 44,
)
USER = uuid.uuid4()


def forge(secret: str = SECRET, algorithm: str = "HS256", **changes: object) -> str:
    now = datetime.now(UTC)
    claims = {"iss": "queryguard", "sub": str(USER), "iat": now, "exp": now + timedelta(minutes=5)}
    claims = {k: v for k, v in {**claims, **changes}.items() if v is not None}
    return jwt.encode(claims, secret, algorithm=algorithm)


def test_a_real_token_works() -> None:
    assert read_access_token(create_access_token(USER, SETTINGS), SETTINGS) == USER
    assert read_access_token(forge(), SETTINGS) == USER


@pytest.mark.parametrize(
    "token",
    [
        "",
        "not.a.token",
        forge(secret="x" * 64),
        forge(secret="", algorithm="none"),
        forge(algorithm="HS512"),
        forge(exp=datetime.now(UTC) - timedelta(seconds=1)),
        forge(exp=None),
        forge(iss="someone-else"),
        forge(sub="not-a-uuid"),
    ],
)
def test_bad_tokens_are_refused(token: str) -> None:
    assert read_access_token(token, SETTINGS) is None


async def test_passwords_are_hashed_with_argon2id() -> None:
    first, second = await hash_password("hello there"), await hash_password("hello there")
    assert first.startswith("$argon2id$")
    assert first != second
    assert await verify_password(first, "hello there")
    assert not await verify_password(first, "wrong")
    assert not await verify_password(None, "no account has this password")
