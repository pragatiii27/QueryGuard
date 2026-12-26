"""Serve the built website from the API's own address. Used by the hosted version."""

from pathlib import Path

from fastapi import FastAPI
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles

from app.core.errors import AppError

_PAGE_HEADERS = {
    # Scripts only from us. Charts and dialogs need inline styles.
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000",
    # Always ask for the newest page. The files it names have a new name after each build.
    "Cache-Control": "no-cache",
}


def add_website(app: FastAPI, folder: Path) -> None:
    """Must be called after the API routes are added, because it answers every other path."""
    page = folder / "index.html"
    if not page.is_file():
        raise RuntimeError(f"WEB_DIR has no index.html: {folder}")
    app.mount("/assets", StaticFiles(directory=folder / "assets"))
    icon = folder / "favicon.svg"

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def website(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise AppError("not_found", "Not Found", 404)
        if path == icon.name and icon.is_file():
            return FileResponse(icon)
        return FileResponse(page, headers=_PAGE_HEADERS)
