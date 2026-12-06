"""Local training dataset endpoints."""

import logging
from hashlib import sha256
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from app.ml.feature_builder import UnsupportedGenreError
from app.schemas.training import TrainingMovie
from app.services.training_csv import MAX_BYTES, CsvImportError, parse_movies
from app.services.training_data import BatchRequestConflict, TrainingData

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


@router.post("/movies/import", status_code=201)
async def import_movies(request: Request, request_id: UUID) -> dict[str, int]:
    training = _get_training(request)
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, {"code": "too_large"})
        content.extend(chunk)
    data = bytes(content)
    try:
        movies = await run_in_threadpool(parse_movies, data, training.features)
        count = await run_in_threadpool(training.add_batch, movies, request_id, sha256(data).digest())
    except CsvImportError as exc:
        raise HTTPException(422, exc.detail) from exc
    except BatchRequestConflict as exc:
        raise HTTPException(409, {"code": "conflict"}) from exc
    except psycopg.Error as exc:
        logger.exception("Failed to import training CSV.")
        raise HTTPException(503, "PostgreSQL training data is unavailable.") from exc
    return {"imported": count}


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
