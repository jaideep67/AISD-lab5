"""Agentic AI alert-triage REST endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.core.schemas import (
    AuditLogEntry,
    DecisionRequest,
    InvestigateRequest,
    InvestigateResponse,
)
from app.services.agent_service import (
    InvestigationAlreadyDecidedError,
    InvestigationNotFoundError,
    agent_service,
)

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.get("/status")
async def get_agent_status() -> dict[str, Any]:
    return agent_service.get_status()


@router.get("/alerts")
async def get_agent_alerts(
    limit: int = Query(default=50, ge=1, le=500),
) -> dict[str, Any]:
    return agent_service.get_alerts(limit=limit)


@router.post("/investigate", response_model=InvestigateResponse)
async def investigate_alert(req: InvestigateRequest) -> InvestigateResponse:
    try:
        return await agent_service.investigate(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/decision", response_model=AuditLogEntry)
async def submit_triage_decision(req: DecisionRequest) -> AuditLogEntry:
    try:
        return agent_service.record_decision(req)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvestigationAlreadyDecidedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/audit-log")
async def get_triage_audit_log(
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    return agent_service.get_audit_log(limit=limit)
