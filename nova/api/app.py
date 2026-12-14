"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from nova import __version__
from nova.api.routes import router
from nova.core.config import get_settings
from nova.core.errors import NovaError
from nova.core.services import Services, build_services

logger = logging.getLogger("nova.api")


def create_app(services: Services | None = None) -> FastAPI:
    settings = services.settings if services is not None else get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owned = app.state.services is None
        if owned:
            app.state.services = await build_services(start_scheduler=True)
            logger.info("NOVA services started")
        yield
        if owned:
            await app.state.services.close()
            logger.info("NOVA services stopped")

    app = FastAPI(
        title="QUADTON NOVA",
        description="Local-first autonomous assistant, coding agent and automation platform.",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.state.services = services
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)

    @app.exception_handler(NovaError)
    async def nova_error_handler(_request: Request, exc: NovaError) -> JSONResponse:
        return JSONResponse(status_code=exc.http_status, content={"error": exc.to_dict()})

    @app.get("/", include_in_schema=False)
    async def root() -> dict:
        return {
            "app": "QUADTON NOVA",
            "version": __version__,
            "docs": "/api/docs",
            "health": "/api/health",
        }

    return app


app = create_app()
