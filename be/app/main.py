"""FastAPI application factory, lifespan management, and router registration."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import Settings, get_settings
from app.ml.model_loader import load_and_validate_artifacts
from app.routers import health, metadata, prediction
from app.services.prediction_service import PredictionService


def _configure_logging(log_level: str) -> None:
    """Configure standard Python logging for the backend service."""
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    _configure_logging(resolved_settings.log_level)
    logger = logging.getLogger(__name__)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Loading and validating ML artifacts (env=%s, model_tag=%s, model_dir=%s, dataset_path=%s)",
            resolved_settings.app_env,
            resolved_settings.model_tag,
            resolved_settings.model_dir,
            resolved_settings.dataset_path,
        )
        artifacts = load_and_validate_artifacts(resolved_settings)
        app.state.artifacts = artifacts
        app.state.prediction_service = PredictionService(
            revenue_model=artifacts.revenue_model,
            hot_model=artifacts.hot_model,
            feature_builder=artifacts.feature_builder,
            director_history=artifacts.director_history,
        )
        app.state.ready = True
        app.state.unavailable_reason = None
        logger.info("ML artifacts loaded and validated successfully.")
        try:
            yield
        finally:
            app.state.ready = False
            app.state.artifacts = None
            app.state.prediction_service = None

    application = FastAPI(
        title="Movie Predictor Inference API",
        description=(
            "Lightweight FastAPI + Scikit-learn inference service predicting "
            "inflation-adjusted movie revenue and hot-movie probability."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    application.state.settings = resolved_settings
    application.state.ready = False
    application.state.artifacts = None
    application.state.prediction_service = None
    application.state.unavailable_reason = "Application startup has not completed."

    if resolved_settings.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Content-Type"],
        )

    application.include_router(health.router)
    application.include_router(metadata.router)
    application.include_router(prediction.router)

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """Return sanitized 422 errors without re-serializing non-finite or internal input."""
        sanitized_errors = [
            {
                "type": err.get("type"),
                "loc": list(err.get("loc", ())),
                "msg": err.get("msg"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": sanitized_errors},
        )

    return application


app = create_app()
