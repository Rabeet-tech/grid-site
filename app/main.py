"""Application factory."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError, ProgrammingError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import config as config_module
from .config import ROOT
from .db import Database
from .middleware import Guard
from .routes import accounts, admin, content, events, overview, pages, public
from .storage import SAFE_NAME, Storage
from .web import error_page

log = logging.getLogger("grid")


def plain_message(error: dict) -> str:
    """Say what to do about a validation error, in words for whoever is filling in the form."""
    kind, ctx, given = error["type"], error.get("ctx", {}), error.get("input")
    if kind == "missing" or given == "" and "literal" not in kind:
        return "Fill this in."
    if kind in {"string_too_short", "too_short"}:
        return f"Use at least {ctx['min_length']} characters." if isinstance(given, str) else "Pick at least one."
    if kind in {"string_too_long", "too_long"}:
        return f"Keep it to {ctx['max_length']} {'characters' if isinstance(given, str) else 'items'} or fewer."
    if kind == "literal_error":
        return "Pick one of the options."
    if kind.startswith(("datetime", "timezone")):
        return "Enter a date and time."
    if kind.startswith("date"):
        return "Enter a date."
    if kind.startswith("int"):
        return "Enter a whole number."
    if kind in {"greater_than_equal", "less_than_equal"}:
        return f"Enter {ctx.get('ge', ctx.get('le'))} or {'more' if 'ge' in ctx else 'less'}."
    if kind == "value_error" and "email" in error["msg"].lower():
        return "Enter a full email address."
    if kind == "extra_forbidden":
        return "This field isn't part of the form."
    return error["msg"].removeprefix("Value error, ")


def is_page(request: Request) -> bool:
    return not request.url.path.startswith(("/api/", "/assets/", "/photos/"))


def create_app() -> FastAPI:
    config = config_module.load()
    app = FastAPI(
        title="G.R.I.D",
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json" if config.docs else None,
    )
    app.state.config = config
    app.state.db = Database(config)
    app.state.storage = Storage(config)
    app.add_middleware(Guard, config=config)
    app.include_router(public.router)
    app.include_router(admin.router)
    app.include_router(accounts.router)
    app.include_router(events.router)
    app.include_router(content.router)
    app.include_router(overview.router)
    app.include_router(pages.router)

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, exc: RequestValidationError):
        """One sentence for people, plus a message per field for forms."""
        errors = {}
        for e in exc.errors():
            name = ".".join(str(p) for p in e["loc"][1:]) or "body"
            errors.setdefault(name, plain_message(e))
        return JSONResponse({"detail": "Check the highlighted fields.", "errors": errors}, 422)

    @app.exception_handler(OperationalError)
    @app.exception_handler(ProgrammingError)
    async def database_down(request: Request, exc: Exception):
        log.error("database error: %s", exc)
        if is_page(request):
            return error_page(request, 503, "")
        return JSONResponse({"detail": "The database is not reachable or not set up yet."}, 503)

    @app.exception_handler(StarletteHTTPException)
    async def refused(request: Request, exc: StarletteHTTPException):
        if is_page(request):
            return error_page(request, exc.status_code, str(exc.detail))
        return JSONResponse({"detail": exc.detail}, exc.status_code, exc.headers)

    @app.exception_handler(Exception)
    async def crashed(request: Request, exc: Exception):
        log.exception("unhandled error", exc_info=exc)
        if is_page(request):
            return error_page(request, 500, "Something broke on our side. Try again in a moment.")
        return JSONResponse({"detail": "Something broke on our side. Try again in a moment."}, 500)

    # On Vercel, everything in public/ is served by the CDN before a request gets here.
    if not config.on_vercel:
        app.mount("/assets", StaticFiles(directory=ROOT / "public" / "assets"), name="assets")

        for name in ("favicon.svg", "share.png", "touch-icon.png"):
            app.add_api_route(f"/{name}", lambda name=name: FileResponse(ROOT / "public" / name), include_in_schema=False)

    @app.get("/photos/{name}", include_in_schema=False)
    def photo(name: str):
        path = config.photo_dir / name
        if not SAFE_NAME.fullmatch(name) or not path.is_file():
            raise HTTPException(404, "Not found.")
        return FileResponse(path)

    return app
