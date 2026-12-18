"""Live monitoring & Mint VM alert ingestion REST endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.core.schemas import (
    LiveAlertItem,
    LiveAlertsResponse,
    LiveIncidentsResponse,
    LiveIngestRequest,
    LiveIngestResponse,
    LiveStartRequest,
    LiveStatusResponse,
)
from app.core.state import runtime_state
from app.services.live_service import (
    LiveDatasetNotFoundError,
    LiveStreamConflictError,
    live_service,
)

router = APIRouter(prefix="/api/live", tags=["live"])


@router.get("/status", response_model=LiveStatusResponse)
async def get_live_status() -> LiveStatusResponse:
    return LiveStatusResponse(**runtime_state.get_live_status_dict())


@router.post("/start-simulated", response_model=LiveStatusResponse)
async def start_simulated_live(req: LiveStartRequest) -> LiveStatusResponse:
    try:
        return await live_service.start_simulated_live(req)
    except LiveStreamConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LiveDatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/stop", response_model=LiveStatusResponse)
async def stop_live() -> LiveStatusResponse:
    return await live_service.stop_live()


@router.post("/ingest", response_model=LiveIngestResponse)
async def ingest_live_alerts(req: LiveIngestRequest) -> LiveIngestResponse:
    return await live_service.ingest_vm_alerts(req)


@router.get("/incidents", response_model=LiveIncidentsResponse)
async def get_live_incidents() -> LiveIncidentsResponse:
    incidents = runtime_state.get_live_incidents()
    return LiveIncidentsResponse(incidents=incidents, total_incidents=len(incidents))


@router.get("/alerts", response_model=LiveAlertsResponse)
async def get_live_alerts(limit: int = Query(default=100, ge=1, le=500)) -> LiveAlertsResponse:
    items, total = runtime_state.get_live_alerts(limit=limit)
    return LiveAlertsResponse(
        alerts=[LiveAlertItem(**item) for item in items],
        total=total,
    )
