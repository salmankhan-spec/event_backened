from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import attendance, attendees, auth, events, health, templates
from app.settings import settings


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name)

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
    app.include_router(events.router)
    app.include_router(attendees.router)
    app.include_router(templates.router)
    app.include_router(attendance.router)
    return app


app = create_app()
