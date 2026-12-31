"""Application factory."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.exc import OperationalError, ProgrammingError

from . import config as config_module
from .config import ROOT
from .db import Database
from .middleware import Guard
from .routes import accounts, admin, public
from .storage import SAFE_NAME, Storage

log = logging.getLogger("grid")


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
    async def database_down(_request: Request, exc: Exception):
        log.error("database error: %s", exc)
        return JSONResponse({"detail": "The database is not reachable or not set up yet."}, 503)

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse(ROOT / "static" / "favicon.svg")

    @app.get("/photos/{name}", include_in_schema=False)
    def photo(name: str):
        path = config.photo_dir / name
        if not SAFE_NAME.fullmatch(name) or not path.is_file():
            raise HTTPException(404, "Not found.")
        return FileResponse(path)

    return app
