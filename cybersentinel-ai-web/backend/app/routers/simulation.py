"""Simulation & Replay REST endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.core.schemas import (
    LiveAlertsResponse,
    SimulationDatasetInfo,
    SimulationStartRequest,
    SimulationStatusResponse,
)
from app.core.state import runtime_state
from app.services.simulation_service import (
    SimulationConflictError,
    SimulationDatasetNotFoundError,
    simulation_service,
)

router = APIRouter(prefix="/api/simulation", tags=["simulation"])


class SimulationDatasetsResponse(BaseModel):
    datasets: list[SimulationDatasetInfo]


@router.get("/datasets", response_model=SimulationDatasetsResponse)
async def list_simulation_datasets() -> SimulationDatasetsResponse:
    return SimulationDatasetsResponse(datasets=simulation_service.list_datasets())


@router.post("/start", response_model=SimulationStatusResponse)
async def start_simulation(req: SimulationStartRequest) -> SimulationStatusResponse:
    try:
        return await simulation_service.start_simulation(req)
    except SimulationConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SimulationDatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/pause", response_model=SimulationStatusResponse)
async def pause_simulation() -> SimulationStatusResponse:
    try:
        return await simulation_service.pause_simulation()
    except SimulationConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/resume", response_model=SimulationStatusResponse)
async def resume_simulation() -> SimulationStatusResponse:
    try:
        return await simulation_service.resume_simulation()
    except SimulationConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/stop", response_model=SimulationStatusResponse)
async def stop_simulation() -> SimulationStatusResponse:
    try:
        return await simulation_service.stop_simulation()
    except SimulationConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/status", response_model=SimulationStatusResponse)
async def get_simulation_status() -> SimulationStatusResponse:
    return simulation_service.get_status()


@router.get("/alerts", response_model=LiveAlertsResponse)
async def get_simulation_alerts(
    limit: int = Query(default=200, ge=1, le=500),
) -> LiveAlertsResponse:
    items, total = runtime_state.get_sim_alerts(limit=limit)
    return LiveAlertsResponse(alerts=items, total=total)
