"""Liveness and readiness probe endpoints."""

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.schemas.prediction import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, status_code=status.HTTP_200_OK)
def health() -> HealthResponse:
    """Return application liveness status."""
    return HealthResponse(status="ok")


@router.get("/ready", response_model=ReadinessResponse, status_code=status.HTTP_200_OK)
def ready(request: Request) -> ReadinessResponse | JSONResponse:
    """Return inference readiness status (200 when ready, 503 when unavailable)."""
    is_ready = bool(getattr(request.app.state, "ready", False))
    artifacts = getattr(request.app.state, "artifacts", None)
    service = getattr(request.app.state, "prediction_service", None)

    if is_ready and artifacts is not None and service is not None:
        return ReadinessResponse(status="ready")

    reason = (
        getattr(request.app.state, "unavailable_reason", None)
        or "Inference artifacts are not loaded or service is unavailable."
    )
    payload = ReadinessResponse(status="unavailable", detail=reason)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload.model_dump(),
    )
