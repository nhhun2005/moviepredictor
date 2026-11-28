"""Unit tests for PredictionRequest validation and FeatureBuilder transformations."""

import copy
import math
import json
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from app.ml.feature_builder import FeatureBuilder, UnsupportedGenreError
from app.schemas.prediction import PredictionRequest
from app.services.director_history_service import DirectorHistoryService, DirectorHistoryStats
import pandas as pd


def _valid_payload() -> dict:
    return {
        "company": "Warner Bros.",
        "director": "Christopher Nolan",
        "actor": "Christian Bale",
        "budget_adj": 150000000,
        "runtime": 120,
        "release_month": 6,
        "release_year": 2027,
        "genres": ["Action", "Science Fiction"],
    }


def test_prediction_request_strips_and_deduplicates_preserving_order() -> None:
    payload = _valid_payload()
    payload["company"] = "  Warner Bros.  "
    payload["director"] = "  Christopher Nolan "
    payload["actor"] = " Christian Bale  "
    payload["genres"] = [" Science Fiction ", "Action", "Science Fiction", "Action"]

    req = PredictionRequest(**payload)
    assert req.company == "Warner Bros."
    assert req.director == "Christopher Nolan"
    assert req.actor == "Christian Bale"
    assert req.genres == ["Science Fiction", "Action"]


@pytest.mark.parametrize("field", ["company", "director", "actor"])
@pytest.mark.parametrize("bad_val", ["", "   ", 123, True, None])
def test_prediction_request_rejects_invalid_strings(field: str, bad_val: object) -> None:
    payload = _valid_payload()
    payload[field] = bad_val
    with pytest.raises(ValidationError):
        PredictionRequest(**payload)


@pytest.mark.parametrize("bad_budget", [0, -100, False, True, float("nan"), float("inf"), float("-inf"), "150000"])
def test_prediction_request_rejects_invalid_budget(bad_budget: object) -> None:
    payload = _valid_payload()
    payload["budget_adj"] = bad_budget
    with pytest.raises(ValidationError):
        PredictionRequest(**payload)


@pytest.mark.parametrize("field", ["runtime", "release_year"])
@pytest.mark.parametrize("bad_int", [0, -1, True, False, 120.5, 120.0, "120"])
def test_prediction_request_rejects_non_strict_positive_ints(field: str, bad_int: object) -> None:
    payload = _valid_payload()
    payload[field] = bad_int
    with pytest.raises(ValidationError):
        PredictionRequest(**payload)


@pytest.mark.parametrize("bad_month", [0, 13, -5, True, False, 6.5, 6.0, "6"])
def test_prediction_request_rejects_invalid_release_month(bad_month: object) -> None:
    payload = _valid_payload()
    payload["release_month"] = bad_month
    with pytest.raises(ValidationError):
        PredictionRequest(**payload)


@pytest.mark.parametrize("bad_genres", [[], "Action", [""], ["   "], [123]])
def test_prediction_request_rejects_invalid_genres_container(bad_genres: object) -> None:
    payload = _valid_payload()
    payload["genres"] = bad_genres
    with pytest.raises(ValidationError):
        PredictionRequest(**payload)


def test_feature_builder_transforms_and_maps_unknown_to_other(
    sample_schema: dict,
    sample_model_info: dict,
) -> None:
    builder = FeatureBuilder(schema=sample_schema, model_info=sample_model_info)
    req = PredictionRequest(
        company="Unknown Studio LLC",
        director="Indie Director",
        actor="Unknown Actor",
        budget_adj=150_000_000.0,
        runtime=142,
        release_month=7,
        release_year=2025,
        genres=["TV Movie", "Action"],
    )
    history = DirectorHistoryStats(dir_prior_n=3, dir_prior_mean_logrev=18.25)

    df = builder.build_features(req, history)

    assert list(df.columns) == sample_model_info["features"]
    assert len(df) == 1
    assert "release_year" not in df.columns

    row = df.iloc[0]
    assert row["company_top"] == "other"
    assert row["director_top"] == "other"
    assert row["actor_top"] == "other"
    assert row["release_month"] == 7
    assert math.isclose(row["log_budget_adj"], float(np.log1p(150_000_000.0)), rel_tol=1e-12)
    assert row["runtime"] == 142
    assert row["dir_prior_n"] == 3
    assert math.isclose(row["dir_prior_mean_logrev"], 18.25, rel_tol=1e-12)
    assert row["genre_Action"] == 1
    assert row["genre_Science_Fiction"] == 0
    assert row["genre_TV_Movie"] == 1


def test_feature_builder_rejects_unsupported_genre_from_schema(
    sample_schema: dict,
    sample_model_info: dict,
) -> None:
    builder = FeatureBuilder(schema=sample_schema, model_info=sample_model_info)
    req = PredictionRequest(
        company="Warner Bros.",
        director="Christopher Nolan",
        actor="Christian Bale",
        budget_adj=10_000_000.0,
        runtime=100,
        release_month=5,
        release_year=2025,
        genres=["Drama"],
    )
    history = DirectorHistoryStats(dir_prior_n=0, dir_prior_mean_logrev=17.5)

    with pytest.raises(UnsupportedGenreError, match="Unsupported genre"):
        builder.build_features(req, history)


def test_feature_builder_validates_genre_columns_against_metadata(
    sample_schema: dict,
    sample_model_info: dict,
) -> None:
    bad_schema = copy.deepcopy(sample_schema)
    bad_schema["genre_columns"].append("genre_Mismatch")

    with pytest.raises(ValueError, match="genre_columns"):
        FeatureBuilder(schema=bad_schema, model_info=sample_model_info)


@pytest.mark.parametrize("director", ["Christopher Nolan", "unknown", "New Director"])
def test_full_28_feature_contract_with_director_service(director: str) -> None:
    """Use production schema and history from both splits without loading model PKLs."""
    model_dir = Path(__file__).resolve().parents[1] / "models"
    schema = json.loads((model_dir / "schema.json").read_text(encoding="utf-8"))
    model_info = json.loads(
        (model_dir / "model_info_director_history.json").read_text(encoding="utf-8")
    )
    history = DirectorHistoryService(pd.DataFrame([
        {"director_main": "Christopher Nolan", "release_year": 2020, "log_revenue_adj": 18., "split": "train"},
        {"director_main": "Christopher Nolan", "release_year": 2024, "log_revenue_adj": 20., "split": "test"},
        {"director_main": "Christopher Nolan", "release_year": 2027, "log_revenue_adj": 22., "split": "test"},
        {"director_main": "unknown", "release_year": 2010, "log_revenue_adj": 16., "split": "train"},
    ]))
    builder = FeatureBuilder(schema, model_info, director_history=history)
    payload = _valid_payload()
    payload["director"] = director
    features = builder.build_features(PredictionRequest(**payload))
    assert features.shape == (1, 28)
    assert features.columns.tolist() == model_info["features"]
    assert "release_year" not in features.columns
    row = features.iloc[0]
    assert row["director_top"] == "other"
    assert row["dir_prior_n"] == (2 if director == "Christopher Nolan" else 0)
    assert row["dir_prior_mean_logrev"] == (19. if director == "Christopher Nolan" else 17.)
    assert row["log_budget_adj"] == pytest.approx(math.log1p(payload["budget_adj"]))
    for genre in schema["valid_values"]["genres"]:
        assert row["genre_" + genre.replace(" ", "_")] == int(genre in payload["genres"])


def test_feature_builder_requires_history_source(sample_schema: dict, sample_model_info: dict) -> None:
    builder = FeatureBuilder(sample_schema, sample_model_info)
    with pytest.raises(ValueError, match="DirectorHistoryService"):
        builder.build_features(PredictionRequest(**_valid_payload()))
