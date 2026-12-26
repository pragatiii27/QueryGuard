"""Error handling, using a small app so no database is involved."""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, Field

from app.core.errors import AppError, register_error_handlers
from app.core.middleware import RequestContextMiddleware


class LoginBody(BaseModel):
    password: str = Field(min_length=50)


@pytest.fixture
def client() -> AsyncClient:
    app = FastAPI()
    register_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)

    @app.get("/crash")
    async def crash() -> None:
        raise RuntimeError("password=topsecret host=10.0.0.5")

    @app.get("/expected")
    async def expected() -> None:
        raise AppError("connection_failed", "Could not connect.", 409)

    @app.post("/login")
    async def login(body: LoginBody) -> None: ...

    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_a_crash_leaks_nothing_but_can_be_traced(client: AsyncClient) -> None:
    response = await client.get("/crash")
    assert response.status_code == 500
    assert "topsecret" not in response.text
    assert "RuntimeError" not in response.text
    assert response.json()["error"]["code"] == "internal_error"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


async def test_expected_errors_use_the_shared_shape(client: AsyncClient) -> None:
    response = await client.get("/expected")
    assert response.status_code == 409
    error = response.json()["error"]
    assert (error["code"], error["message"]) == ("connection_failed", "Could not connect.")


async def test_validation_errors_do_not_echo_the_password(client: AsyncClient) -> None:
    response = await client.post("/login", json={"password": "my-real-password"})
    assert response.status_code == 422
    assert "my-real-password" not in response.text
    assert response.json()["error"]["details"][0]["field"] == "body.password"


async def test_unknown_page_uses_the_shared_shape(client: AsyncClient) -> None:
    response = await client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("bad_id", ["x", "a" * 65, "abc12345 injected=1", 'abc"12345'])
async def test_unsafe_request_ids_are_replaced(client: AsyncClient, bad_id: str) -> None:
    response = await client.get("/nope", headers={"X-Request-ID": bad_id})
    assert response.headers["x-request-id"] != bad_id


async def test_safe_request_id_is_kept(client: AsyncClient) -> None:
    response = await client.get("/nope", headers={"X-Request-ID": "trace-12345678"})
    assert response.headers["x-request-id"] == "trace-12345678"
