"""Metadata endpoint exposing valid schema vocabularies and observed ranges."""

from fastapi import APIRouter, HTTPException, Request, status

from app.schemas.prediction import MetadataResponse

router = APIRouter(prefix="/api/v1", tags=["metadata"])


@router.get("/metadata", response_model=MetadataResponse, status_code=status.HTTP_200_OK)
def get_metadata(request: Request) -> MetadataResponse:
    """Return valid feature vocabularies, director union, and observed dataset ranges."""
    is_ready = bool(getattr(request.app.state, "ready", False))
    artifacts = getattr(request.app.state, "artifacts", None)
    if not is_ready or artifacts is None:
        reason = (
            getattr(request.app.state, "unavailable_reason", None)
            or "Inference metadata is unavailable."
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=reason,
        )
    return artifacts.metadata
