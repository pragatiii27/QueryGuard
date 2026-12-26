"""The hosted version serves the website and the API from one address."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.errors import register_error_handlers
from app.core.website import add_website


async def test_pages_files_and_unknown_api_paths(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "a.js").write_text("js")
    (tmp_path / "index.html").write_text("page")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path.parent / "secret.txt").write_text("secret")
    app = FastAPI()
    register_error_handlers(app)
    add_website(app, tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for path in ("/", "/ask/123", "/login"):
            response = await client.get(path)
            assert response.text == "page"
            assert "default-src 'self'" in response.headers["Content-Security-Policy"]
        assert (await client.head("/")).status_code == 200
        assert (await client.get("/assets/a.js")).text == "js"
        assert (await client.get("/favicon.svg")).headers["content-type"] == "image/svg+xml"
        # A wrong API path must not look like a page, and nothing outside may be read.
        assert (await client.get("/api/v1/nope")).json()["error"]["code"] == "not_found"
        for path in (
            "/assets/../../secret.txt",
            "/assets/%2e%2e/%2e%2e/secret.txt",
            "/../secret.txt",
        ):
            assert "secret" not in (await client.get(path)).text


def test_a_missing_build_stops_the_start(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="no index"):
        add_website(FastAPI(), tmp_path)
