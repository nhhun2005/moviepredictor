"""Local training dataset endpoints."""

import logging

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response

from app.ml.feature_builder import UnsupportedGenreError
from app.schemas.training import TrainingMovie
from app.services.training_data import TrainingData

router = APIRouter(prefix="/api/v1/training", tags=["training"])
logger = logging.getLogger(__name__)


def _get_training(request: Request) -> TrainingData:
    training = request.app.state.training
    if training is None:
        raise HTTPException(503, "PostgreSQL training data is not configured.")
    return training


@router.post("/movies", status_code=201)
def add_movie(movie: TrainingMovie, request: Request) -> dict[str, int]:
    training = _get_training(request)
    try:
        return {"id": training.add(movie)}
    except UnsupportedGenreError as exc:
        raise HTTPException(422, [{"loc": ["body", "genres"], "msg": str(exc)}]) from exc
    except psycopg.DataError as exc:
        raise HTTPException(422, "Movie data contains unsupported values.") from exc
    except psycopg.Error as exc:
        logger.exception("Failed to save training movie.")
        raise HTTPException(503, "PostgreSQL training data is unavailable.") from exc


@router.get("/movies.csv", response_class=Response)
def export_movies(request: Request) -> Response:
    training = _get_training(request)
    try:
        content = training.export_csv()
    except psycopg.Error as exc:
        logger.exception("Failed to export training data.")
        raise HTTPException(503, "PostgreSQL training data is unavailable.") from exc
    return Response(
        content,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="movies_train.csv"'},
    )
