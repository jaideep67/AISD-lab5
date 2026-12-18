"""FastAPI application entrypoint for CyberSentinel AI backend."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.v2_bridge import get_model_bundle
from app.core.ws_manager import ws_router
from app.routers import agent, analytics, health, live, simulation
from app.services.live_service import live_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    get_model_bundle()
    if settings.live_csv:
        await live_service.start_csv_tailer(settings.live_csv)
    try:
        yield
    finally:
        await live_service.stop_csv_tailer()
        await live_service.stop_live()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="CyberSentinel AI Backend",
        version="2.0.0",
        description="Real-time hybrid NIDS bridge, replay engine, verified analytics, and agentic triage API.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(live.router)
    app.include_router(simulation.router)
    app.include_router(analytics.router)
    app.include_router(agent.router)
    app.include_router(ws_router)
    return app


app = create_app()
