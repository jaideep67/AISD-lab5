"""Shared pytest fixtures for CyberSentinel AI backend tests."""
from __future__ import annotations

import asyncio
from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.state import runtime_state  # noqa: E402
from app.core.ws_manager import ws_router  # noqa: E402
from app.routers import health, live  # noqa: E402
from app.services.live_service import live_service  # noqa: E402


def build_live_test_app() -> FastAPI:
    """Create a FastAPI app mounting Wave 1 routers (health, live, ws_router)."""
    app = FastAPI(title="CyberSentinel Live Test App")
    app.include_router(health.router)
    app.include_router(live.router)
    app.include_router(ws_router)
    return app


@pytest.fixture(autouse=True)
def clean_runtime_state():
    """Reset shared runtime state and stop any running tasks before/after each test."""
    runtime_state.reset_all()
    yield
    try:
        loop = asyncio.get_event_loop()
        if not loop.is_running() and not loop.is_closed():
            loop.run_until_complete(live_service.stop_live())
    except Exception:
        pass
    runtime_state.reset_all()


@pytest.fixture()
def live_client():
    app = build_live_test_app()
    with TestClient(app) as client:
        yield client
