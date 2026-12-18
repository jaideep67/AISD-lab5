"""Dataset & ML Analytics REST endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.services import analytics_service

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary")
async def get_analytics_summary() -> dict[str, Any]:
    """Return verified model metadata, dataset breakdowns, headline metrics, evolution, and limits."""
    return analytics_service.get_summary()


@router.get("/results")
async def get_analytics_results() -> dict[str, Any]:
    """Return rules_vs_ml, shared_eval (with NaNs -> null), unseen_eval, and labeled trap comparison."""
    return analytics_service.get_results()


@router.get("/features")
async def get_analytics_features() -> dict[str, Any]:
    """Return feature selection lineage, MI scores, F1-by-k, rule thresholds, and 66 feature groups."""
    return analytics_service.get_features()


@router.get("/confusion-matrix")
async def get_confusion_matrices() -> dict[str, Any]:
    """Return descriptors and asset URLs for confusion matrices and EDA figures."""
    return analytics_service.get_confusion_matrices()


@router.get("/assets/{filename}")
async def get_analytics_asset(filename: str) -> FileResponse:
    """Serve allowlisted confusion-matrix or EDA PNG files; reject unknown or traversal paths."""
    asset_path = analytics_service.resolve_asset_path(filename)
    if asset_path is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    return FileResponse(path=str(asset_path), media_type="image/png", filename=filename)
