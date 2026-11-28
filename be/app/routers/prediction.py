"""Prediction endpoint for independent revenue and hot-movie inference."""

import logging

from fastapi import APIRouter, HTTPException, Request, status

from app.ml.feature_builder import UnsupportedGenreError
from app.schemas.prediction import PredictionRequest, PredictionResponse
from app.services.prediction_service import InferenceIntegrityError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["predictions"])


@router.post("/predictions", response_model=PredictionResponse, status_code=status.HTTP_200_OK)
def create_prediction(payload: PredictionRequest, request: Request) -> PredictionResponse:
    """Run independent revenue regression and hot-status classification for a movie."""
    is_ready = bool(getattr(request.app.state, "ready", False))
    service = getattr(request.app.state, "prediction_service", None)
    if not is_ready or service is None:
        reason = (
            getattr(request.app.state, "unavailable_reason", None)
            or "Inference service is unavailable."
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=reason,
        )

    try:
        return service.predict(payload)
    except UnsupportedGenreError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=[
                {
                    "loc": ["body", "genres"],
                    "msg": str(exc),
                    "type": "value_error",
                }
            ],
        ) from exc
    except InferenceIntegrityError as exc:
        logger.error("Inference integrity failure: %s", exc)
        request.app.state.ready = False
        request.app.state.unavailable_reason = "Inference service failed output integrity validation."
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Inference service is unavailable.",
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected internal error during prediction inference.")
        request.app.state.ready = False
        request.app.state.unavailable_reason = (
            "Inference service encountered an unexpected internal error."
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal inference error.",
        ) from exc
