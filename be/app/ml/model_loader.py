"""Artifact loading and strict startup contract validation."""

from dataclasses import dataclass
import json
import logging
import math
from pathlib import Path
from typing import Any

import joblib
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.exceptions import NotFittedError
from sklearn.pipeline import Pipeline
from sklearn.utils.validation import check_is_fitted

from app.config import Settings
from app.ml.feature_builder import FeatureBuilder, genre_to_column_name
from app.schemas.prediction import MetadataResponse, NumericRange, PredictionRequest
from app.services.director_history_service import (
    DatasetValidationError,
    DirectorHistoryService,
)
from app.services.prediction_service import InferenceIntegrityError, PredictionService

logger = logging.getLogger(__name__)

EXPECTED_HISTORY_FEATURES = {"dir_prior_n", "dir_prior_mean_logrev"}

REGRESSION_ESTIMATOR_MAP: dict[str, tuple[type[Any], ...]] = {
    "RF": (RandomForestRegressor,),
}

CLASSIFICATION_ESTIMATOR_MAP: dict[str, tuple[type[Any], ...]] = {
    "RF": (RandomForestClassifier,),
}


class ArtifactLoadError(RuntimeError):
    """Raised when required model artifacts, metadata, or dataset fail validation."""


@dataclass(frozen=True)
class LoadedArtifacts:
    """Validated runtime artifacts held in application state."""

    revenue_model: Pipeline
    hot_model: Pipeline
    model_info: dict[str, Any]
    schema: dict[str, Any]
    director_history: DirectorHistoryService
    feature_builder: FeatureBuilder
    metadata: MetadataResponse


def _load_json_dict(path: Path, label: str) -> dict[str, Any]:
    """Load a JSON file and ensure it parses to a JSON object."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception as exc:
        raise ArtifactLoadError(f"Failed to load {label} JSON from '{path}': {exc}") from exc
    if not isinstance(data, dict):
        raise ArtifactLoadError(f"{label} JSON at '{path}' must be an object.")
    return data


def _validate_metadata_and_schema(
    model_info: dict[str, Any],
    schema: dict[str, Any],
    expected_tag: str,
) -> list[str]:
    """Validate model_info and schema consistency and return ordered feature names."""
    if model_info.get("tag") != expected_tag:
        raise ArtifactLoadError(
            f"model_info tag mismatch: expected '{expected_tag}', got '{model_info.get('tag')}'."
        )

    features = model_info.get("features")
    if not isinstance(features, list) or not features or not all(isinstance(f, str) for f in features):
        raise ArtifactLoadError("model_info 'features' must be a non-empty list of strings.")
    if len(set(features)) != len(features):
        raise ArtifactLoadError("model_info 'features' contains duplicate entries.")

    schema_features = schema.get("feature_columns")
    if (
        not isinstance(schema_features, list)
        or not schema_features
        or not all(isinstance(f, str) and f.strip() for f in schema_features)
    ):
        raise ArtifactLoadError(
            "schema 'feature_columns' must be a non-empty list of non-empty strings."
        )
    if len(set(schema_features)) != len(schema_features):
        raise ArtifactLoadError("schema 'feature_columns' contains duplicate entries.")

    extra_in_model = set(features) - set(schema_features)
    missing_from_model = set(schema_features) - set(features)
    if missing_from_model:
        raise ArtifactLoadError(
            f"model_info 'features' is missing schema base features: {sorted(missing_from_model)}"
        )
    if extra_in_model != EXPECTED_HISTORY_FEATURES:
        raise ArtifactLoadError(
            "model_info 'features' must add exactly the two director history features "
            f"{sorted(EXPECTED_HISTORY_FEATURES)} to schema 'feature_columns', got {sorted(extra_in_model)}."
        )

    valid_values = schema.get("valid_values")
    if not isinstance(valid_values, dict):
        raise ArtifactLoadError("schema is missing 'valid_values'.")

    for key in ("companies", "directors", "actors", "genres"):
        val = valid_values.get(key)
        if (
            not isinstance(val, list)
            or not val
            or not all(isinstance(item, str) and item.strip() for item in val)
        ):
            raise ArtifactLoadError(
                f"schema 'valid_values.{key}' must be a non-empty list of non-empty strings."
            )

    genres = valid_values["genres"]
    if len(set(genres)) != len(genres):
        raise ArtifactLoadError("schema 'valid_values.genres' contains duplicate entries.")
    genre_cols = [genre_to_column_name(genre) for genre in genres]
    if len(set(genre_cols)) != len(genre_cols):
        raise ArtifactLoadError(
            "schema 'valid_values.genres' produces colliding feature column names."
        )

    months = valid_values.get("release_month")
    if (
        not isinstance(months, list)
        or not months
        or any(isinstance(m, bool) or not isinstance(m, int) or m < 1 or m > 12 for m in months)
    ):
        raise ArtifactLoadError(
            "schema 'valid_values.release_month' must be a non-empty list of integers between 1 and 12."
        )
    if len(set(months)) != len(months):
        raise ArtifactLoadError("schema 'valid_values.release_month' contains duplicate entries.")

    for range_key in ("runtime_range", "budget_adj_range_usd"):
        r = valid_values.get(range_key)
        if (
            not isinstance(r, list)
            or len(r) != 2
            or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in r)
        ):
            raise ArtifactLoadError(
                f"schema 'valid_values.{range_key}' must be a two-element numeric list."
            )
        low, high = float(r[0]), float(r[1])
        if not (math.isfinite(low) and math.isfinite(high)) or low <= 0 or high <= 0 or low >= high:
            raise ArtifactLoadError(
                f"schema 'valid_values.{range_key}' must be finite, positive, and ascending (min < max)."
            )

    if "notes" in schema:
        notes = schema["notes"]
        if not isinstance(notes, list) or not all(isinstance(n, str) for n in notes):
            raise ArtifactLoadError("schema 'notes' must be a list of strings when provided.")

    task = schema.get("task")
    if not isinstance(task, dict) or not isinstance(task.get("hot_definition"), str) or not task["hot_definition"].strip():
        raise ArtifactLoadError("schema 'task.hot_definition' must be a non-empty string.")

    return list(features)


def _validate_pipeline_feature_names(
    pipeline: Pipeline,
    expected_features: list[str],
    model_name: str,
) -> None:
    """Verify pipeline feature_names_in_ matches expected ordered metadata features."""
    feature_names_in = getattr(pipeline, "feature_names_in_", None)
    if feature_names_in is None:
        pre = pipeline.named_steps.get("pre")
        feature_names_in = getattr(pre, "feature_names_in_", None)
    if feature_names_in is None:
        raise ArtifactLoadError(
            f"{model_name} does not expose 'feature_names_in_' for contract verification."
        )
    actual_features = list(feature_names_in)
    if actual_features != expected_features:
        raise ArtifactLoadError(
            f"{model_name} feature_names_in_ does not match ordered model_info features. "
            f"Expected {len(expected_features)} features {expected_features}, "
            f"got {len(actual_features)} features {actual_features}."
        )


def _validate_regression_pipeline(
    pipeline: Any,
    model_info: dict[str, Any],
    expected_features: list[str],
) -> Pipeline:
    """Validate fitted regression Pipeline -> ColumnTransformer + TransformedTargetRegressor."""
    if not isinstance(pipeline, Pipeline):
        raise ArtifactLoadError(
            f"Revenue artifact must be a sklearn Pipeline, got {type(pipeline).__name__}."
        )
    if "pre" not in pipeline.named_steps or "model" not in pipeline.named_steps:
        raise ArtifactLoadError(
            f"Revenue Pipeline must contain 'pre' and 'model' steps, got {list(pipeline.named_steps.keys())}."
        )

    pre_step = pipeline.named_steps["pre"]
    if not isinstance(pre_step, ColumnTransformer):
        raise ArtifactLoadError(
            f"Revenue Pipeline 'pre' step must be ColumnTransformer, got {type(pre_step).__name__}."
        )

    model_step = pipeline.named_steps["model"]
    if not isinstance(model_step, TransformedTargetRegressor):
        raise ArtifactLoadError(
            "Revenue Pipeline 'model' step must be TransformedTargetRegressor, "
            f"got {type(model_step).__name__}."
        )

    try:
        check_is_fitted(pipeline)
        check_is_fitted(model_step)
        unwrapped_regressor = model_step.regressor_
        check_is_fitted(unwrapped_regressor)
    except (NotFittedError, AttributeError) as exc:
        raise ArtifactLoadError(f"Revenue model pipeline is not properly fitted: {exc}") from exc

    best_reg = str(model_info.get("best_regression", "")).strip()
    expected_types = REGRESSION_ESTIMATOR_MAP.get(best_reg)
    if expected_types is None:
        raise ArtifactLoadError(
            f"Unsupported 'best_regression' value in model_info: '{best_reg}'."
        )
    if not isinstance(unwrapped_regressor, expected_types):
        raise ArtifactLoadError(
            f"Regression estimator mismatch: model_info specifies '{best_reg}' "
            f"({[t.__name__ for t in expected_types]}), "
            f"but artifact contains {type(unwrapped_regressor).__name__}."
        )

    _validate_pipeline_feature_names(pipeline, expected_features, "Revenue model")
    return pipeline


def _validate_classification_pipeline(
    pipeline: Any,
    model_info: dict[str, Any],
    expected_features: list[str],
) -> Pipeline:
    """Validate fitted classification Pipeline -> ColumnTransformer + binary classifier."""
    if not isinstance(pipeline, Pipeline):
        raise ArtifactLoadError(
            f"Hot classification artifact must be a sklearn Pipeline, got {type(pipeline).__name__}."
        )
    if "pre" not in pipeline.named_steps or "model" not in pipeline.named_steps:
        raise ArtifactLoadError(
            f"Hot Pipeline must contain 'pre' and 'model' steps, got {list(pipeline.named_steps.keys())}."
        )

    pre_step = pipeline.named_steps["pre"]
    if not isinstance(pre_step, ColumnTransformer):
        raise ArtifactLoadError(
            f"Hot Pipeline 'pre' step must be ColumnTransformer, got {type(pre_step).__name__}."
        )

    classifier_step = pipeline.named_steps["model"]
    try:
        check_is_fitted(pipeline)
        check_is_fitted(classifier_step)
    except (NotFittedError, AttributeError) as exc:
        raise ArtifactLoadError(f"Hot classification pipeline is not properly fitted: {exc}") from exc

    best_clf = str(model_info.get("best_classification", "")).strip()
    expected_types = CLASSIFICATION_ESTIMATOR_MAP.get(best_clf)
    if expected_types is None:
        raise ArtifactLoadError(
            f"Unsupported 'best_classification' value in model_info: '{best_clf}'."
        )
    if not isinstance(classifier_step, expected_types):
        raise ArtifactLoadError(
            f"Classification estimator mismatch: model_info specifies '{best_clf}' "
            f"({[t.__name__ for t in expected_types]}), "
            f"but artifact contains {type(classifier_step).__name__}."
        )

    if not hasattr(pipeline, "predict_proba") or not callable(pipeline.predict_proba):
        raise ArtifactLoadError("Hot classification pipeline does not expose predict_proba().")

    classes = getattr(pipeline, "classes_", None)
    if classes is None:
        classes = getattr(classifier_step, "classes_", None)
    if classes is None:
        raise ArtifactLoadError("Hot classification model does not expose 'classes_'.")
    class_list = list(classes)
    if len(class_list) != 2 or set(class_list) != {0, 1}:
        raise ArtifactLoadError(
            f"Hot classification model must have binary classes {{0, 1}}, got {class_list}."
        )

    _validate_pipeline_feature_names(pipeline, expected_features, "Hot classification model")
    return pipeline


def _build_metadata_response(
    schema: dict[str, Any],
    director_history: DirectorHistoryService,
) -> MetadataResponse:
    """Construct the metadata API payload from schema.json and historical directors."""
    valid_values = schema["valid_values"]
    schema_directors = [str(d) for d in valid_values["directors"]]
    has_other = "other" in schema_directors

    combined_directors = {
        d for d in schema_directors if d != "other" and d != "unknown"
    } | {
        d for d in director_history.historical_directors if d != "unknown"
    }
    sorted_directors = sorted(combined_directors)
    if has_other:
        sorted_directors.append("other")

    runtime_range = valid_values["runtime_range"]
    budget_range = valid_values["budget_adj_range_usd"]

    return MetadataResponse(
        companies=[str(c) for c in valid_values["companies"]],
        directors=sorted_directors,
        actors=[str(a) for a in valid_values["actors"]],
        genres=[str(g) for g in valid_values["genres"]],
        release_months=[int(m) for m in valid_values["release_month"]],
        runtime_range=NumericRange(min=float(runtime_range[0]), max=float(runtime_range[1])),
        budget_adj_range_usd=NumericRange(min=float(budget_range[0]), max=float(budget_range[1])),
        budget_currency="USD",
        budget_reference_year=2010,
        hot_definition=str(schema["task"]["hot_definition"]),
        ranges_are_observed_only=True,
        notes=[str(n) for n in schema.get("notes", [])],
    )


def _run_startup_probe(
    revenue_model: Pipeline,
    hot_model: Pipeline,
    feature_builder: FeatureBuilder,
    director_history: DirectorHistoryService,
    schema: dict[str, Any],
) -> None:
    """Execute one real inference probe during startup to confirm end-to-end readiness."""
    valid_values = schema["valid_values"]
    sample_request = PredictionRequest(
        company=str(valid_values["companies"][0]),
        director=str(valid_values["directors"][0]),
        actor=str(valid_values["actors"][0]),
        budget_adj=10_000_000.0,
        runtime=120,
        release_month=int(valid_values["release_month"][0]),
        release_year=2020,
        genres=[str(valid_values["genres"][0])],
    )
    service = PredictionService(
        revenue_model=revenue_model,
        hot_model=hot_model,
        feature_builder=feature_builder,
        director_history=director_history,
    )
    try:
        probe_result = service.predict(sample_request)
    except InferenceIntegrityError as exc:
        raise ArtifactLoadError(f"Startup inference probe failed integrity check: {exc}") from exc
    except Exception as exc:
        raise ArtifactLoadError(f"Startup inference probe failed unexpectedly: {exc}") from exc

    logger.info(
        "Startup inference probe succeeded (predicted_revenue=%.2f, hot_probability=%.4f, is_hot=%s)",
        probe_result.predicted_revenue,
        probe_result.hot_probability,
        probe_result.is_hot,
    )


def load_and_validate_artifacts(settings: Settings) -> LoadedArtifacts:
    """Load and validate all model files, schema, metadata, and historical dataset."""
    model_dir = settings.model_dir
    tag = settings.model_tag

    revenue_model_path = model_dir / f"revenue_model_final_{tag}.pkl"
    hot_model_path = model_dir / f"hot_model_final_{tag}.pkl"
    model_info_path = model_dir / f"model_info_{tag}.json"
    schema_path = model_dir / "schema.json"
    dataset_path = settings.dataset_path

    required_paths = {
        "revenue_model": revenue_model_path,
        "hot_model": hot_model_path,
        "model_info": model_info_path,
        "schema": schema_path,
        "dataset": dataset_path,
    }
    missing = [f"{name} ({path})" for name, path in required_paths.items() if not path.is_file()]
    if missing:
        raise ArtifactLoadError(
            "Missing required artifact file(s): " + "; ".join(missing)
        )

    model_info = _load_json_dict(model_info_path, "model_info")
    schema = _load_json_dict(schema_path, "schema")
    expected_features = _validate_metadata_and_schema(model_info, schema, tag)

    try:
        director_history = DirectorHistoryService.from_csv(dataset_path)
    except DatasetValidationError as exc:
        raise ArtifactLoadError(f"Dataset validation failed: {exc}") from exc

    try:
        feature_builder = FeatureBuilder(
            schema=schema, model_info=model_info, director_history=director_history
        )
    except ValueError as exc:
        raise ArtifactLoadError(f"Feature contract validation failed: {exc}") from exc

    try:
        raw_revenue_model = joblib.load(revenue_model_path)
    except Exception as exc:
        raise ArtifactLoadError(
            f"Failed to deserialize revenue model from '{revenue_model_path}': {exc}"
        ) from exc

    try:
        raw_hot_model = joblib.load(hot_model_path)
    except Exception as exc:
        raise ArtifactLoadError(
            f"Failed to deserialize hot classification model from '{hot_model_path}': {exc}"
        ) from exc

    revenue_model = _validate_regression_pipeline(
        raw_revenue_model, model_info, expected_features
    )
    hot_model = _validate_classification_pipeline(
        raw_hot_model, model_info, expected_features
    )

    _run_startup_probe(
        revenue_model=revenue_model,
        hot_model=hot_model,
        feature_builder=feature_builder,
        director_history=director_history,
        schema=schema,
    )

    metadata = _build_metadata_response(schema=schema, director_history=director_history)

    return LoadedArtifacts(
        revenue_model=revenue_model,
        hot_model=hot_model,
        model_info=model_info,
        schema=schema,
        director_history=director_history,
        feature_builder=feature_builder,
        metadata=metadata,
    )
