from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.routers import attendance, attendees, auth, events, health, organizers, superadmins, templates
from app.settings import settings


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name)

    @app.exception_handler(OperationalError)
    async def _db_operational_error(_: Request, __: OperationalError):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Database connection failed. Ensure Postgres is running and DATABASE_URL/POSTGRES_* are correct.",
            },
        )

    @app.exception_handler(ProgrammingError)
    async def _db_programming_error(_: Request, exc: ProgrammingError):
        message = str(getattr(exc, "orig", "") or "")
        if "relation \"users\" does not exist" in message or "UndefinedTableError" in message:
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "Database schema not ready. Run yoyo migrations (backened/migrations).",
                },
            )
        return JSONResponse(status_code=500, content={"detail": "Database error"})

    allow_origin_regex = None
    if settings.environment == "dev":
        allow_origin_regex = r"^http://(localhost|127\\.0\\.0\\.1)(:\\d+)?$"

    if settings.cors_origins or allow_origin_regex:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_origin_regex=allow_origin_regex,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(organizers.router)
    app.include_router(superadmins.router)
    app.include_router(events.router)
    app.include_router(attendees.router)
    app.include_router(templates.router)
    app.include_router(attendance.router)
    return app


app = create_app()
