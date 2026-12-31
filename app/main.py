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
from .routes import accounts, admin, content, events, pages, public
from .storage import SAFE_NAME, Storage
from .web import error_page

log = logging.getLogger("grid")


def is_page(request: Request) -> bool:
    return not request.url.path.startswith(("/api/", "/assets/", "/photos/"))


def create_app() -> FastAPI:
    config = config_module.load()
    app = FastAPI(
        title="G.R.I.D",
        docs_url="/docs" if config.docs else None,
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
    app.include_router(pages.router)

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, exc: RequestValidationError):
        """One sentence for people, plus a message per field for forms."""
        errors = {}
        for e in exc.errors():
            name = ".".join(str(p) for p in e["loc"][1:]) or "body"
            errors.setdefault(name, e["msg"].removeprefix("Value error, "))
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

        @app.get("/favicon.svg", include_in_schema=False)
        def favicon():
            return FileResponse(ROOT / "public" / "favicon.svg")

    @app.get("/photos/{name}", include_in_schema=False)
    def photo(name: str):
        path = config.photo_dir / name
        if not SAFE_NAME.fullmatch(name) or not path.is_file():
            raise HTTPException(404, "Not found.")
        return FileResponse(path)

    return app
