"""Health and system status router."""
from __future__ import annotations

from fastapi import APIRouter

from app.core.schemas import HealthResponse
from app.core.state import runtime_state
from app.core.v2_bridge import get_model_bundle, get_thresholds, list_available_datasets
from app.services.agent_service import _resolve_llm_runtime

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def get_health() -> HealthResponse:
    llm_configured, llm_provider, _ = _resolve_llm_runtime()

    model_loaded = False
    feat_count = 0
    classes: list[str] = []
    try:
        _, feat_order, model_classes = get_model_bundle()
        model_loaded = True
        feat_count = len(feat_order)
        classes = list(model_classes)
    except Exception:
        model_loaded = False

    active_live = runtime_state.live_source if runtime_state.live_running else None

    return HealthResponse(
        status="ok" if model_loaded else "degraded",
        model_loaded=model_loaded,
        model_version="v5",
        features_count=feat_count,
        classes=classes,
        thresholds=get_thresholds(),
        datasets_available=list_available_datasets(),
        llm_configured=llm_configured,
        llm_provider=llm_provider,
        active_live_source=active_live,
        active_simulation_state=runtime_state.sim_state,
    )
