"""Unit tests for ModelLoader validation, error diagnostics, and path resolution."""

import copy
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.config import BACKEND_ROOT, Settings
from app.ml.model_loader import ArtifactLoadError, load_and_validate_artifacts
from tests.conftest import build_fitted_pipelines


def _write_valid_artifact_bundle(
    base_dir: Path,
    schema: dict,
    model_info: dict,
    history_df: pd.DataFrame,
) -> Settings:
    model_dir = base_dir / "models"
    data_dir = base_dir / "data"
    model_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    reg_pipe, clf_pipe = build_fitted_pipelines(model_info["features"])
    tag = model_info["tag"]

    joblib.dump(reg_pipe, model_dir / f"revenue_model_final_{tag}.pkl")
    joblib.dump(clf_pipe, model_dir / f"hot_model_final_{tag}.pkl")
    (model_dir / f"model_info_{tag}.json").write_text(json.dumps(model_info), encoding="utf-8")
    (model_dir / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
    history_df.to_csv(data_dir / "movies_clean.csv", index=False)

    return Settings(
        model_dir=model_dir,
        dataset_path=data_dir / "movies_clean.csv",
        model_tag=tag,
    )


def test_settings_resolves_relative_paths_regardless_of_cwd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(model_dir=Path("models"), dataset_path=Path("data/movies_clean.csv"))
    assert settings.model_dir == (BACKEND_ROOT / "models").resolve()
    assert settings.dataset_path == (BACKEND_ROOT / "data/movies_clean.csv").resolve()


def test_load_and_validate_artifacts_succeeds_on_valid_bundle(
    tmp_path: Path,
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
) -> None:
    settings = _write_valid_artifact_bundle(tmp_path, sample_schema, sample_model_info, sample_history_df)
    artifacts = load_and_validate_artifacts(settings)
    assert artifacts.model_info["tag"] == "director_history"
    assert "Indie Director" in artifacts.metadata.directors
    assert "unknown" not in artifacts.metadata.directors


def test_load_artifacts_fails_when_file_missing(
    tmp_path: Path,
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
) -> None:
    settings = _write_valid_artifact_bundle(tmp_path, sample_schema, sample_model_info, sample_history_df)
    (settings.model_dir / "schema.json").unlink()
    with pytest.raises(ArtifactLoadError, match="Missing required artifact"):
        load_and_validate_artifacts(settings)


def test_load_artifacts_fails_on_corrupt_pickle(
    tmp_path: Path,
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
) -> None:
    settings = _write_valid_artifact_bundle(tmp_path, sample_schema, sample_model_info, sample_history_df)
    (settings.model_dir / "revenue_model_final_director_history.pkl").write_bytes(b"corrupt")
    with pytest.raises(ArtifactLoadError, match="Failed to deserialize revenue model"):
        load_and_validate_artifacts(settings)


def test_load_artifacts_fails_on_estimator_type_mismatch(
    tmp_path: Path,
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
) -> None:
    settings = _write_valid_artifact_bundle(tmp_path, sample_schema, sample_model_info, sample_history_df)
    # Replace regression pipeline with LinearRegression without TransformedTargetRegressor
    x_df = pd.DataFrame(
        [
            {
                "company_top": "Warner Bros.",
                "director_top": "Christopher Nolan",
                "actor_top": "Christian Bale",
                "release_month": 6,
                "log_budget_adj": 18.0,
                "runtime": 120,
                "dir_prior_n": 1,
                "dir_prior_mean_logrev": 18.0,
                "genre_Action": 1,
                "genre_Science_Fiction": 0,
                "genre_TV_Movie": 0,
            }
        ],
        columns=sample_model_info["features"],
    )
    bad_pipe = Pipeline(
        steps=[
            (
                "pre",
                ColumnTransformer(
                    [
                        ("cat", OneHotEncoder(handle_unknown="ignore"), ["company_top", "director_top", "actor_top", "release_month"]),
                        ("num", StandardScaler(), ["log_budget_adj", "runtime", "dir_prior_n", "dir_prior_mean_logrev"]),
                    ],
                    remainder="passthrough",
                ),
            ),
            ("model", LinearRegression()),
        ]
    )
    bad_pipe.fit(x_df, np.array([18.0]))
    joblib.dump(bad_pipe, settings.model_dir / "revenue_model_final_director_history.pkl")

    with pytest.raises(ArtifactLoadError, match="TransformedTargetRegressor"):
        load_and_validate_artifacts(settings)


def test_load_artifacts_fails_on_feature_order_mismatch(
    tmp_path: Path,
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
) -> None:
    settings = _write_valid_artifact_bundle(tmp_path, sample_schema, sample_model_info, sample_history_df)
    swapped = copy.deepcopy(sample_model_info)
    swapped["features"][0], swapped["features"][1] = swapped["features"][1], swapped["features"][0]
    (settings.model_dir / "model_info_director_history.json").write_text(json.dumps(swapped), encoding="utf-8")

    with pytest.raises(ArtifactLoadError, match="feature_names_in_"):
        load_and_validate_artifacts(settings)


def test_load_artifacts_fails_on_non_binary_classifier_classes(
    tmp_path: Path,
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
) -> None:
    settings = _write_valid_artifact_bundle(tmp_path, sample_schema, sample_model_info, sample_history_df)
    _, clf_pipe = build_fitted_pipelines(sample_model_info["features"])
    # Refit with 3 classes [0, 1, 2]
    x_df = pd.DataFrame(
        [
            {
                "company_top": "Warner Bros.",
                "director_top": "Christopher Nolan",
                "actor_top": "Christian Bale",
                "release_month": 6,
                "log_budget_adj": 16.0 + i,
                "runtime": 100 + i,
                "dir_prior_n": i,
                "dir_prior_mean_logrev": 17.0,
                "genre_Action": 1,
                "genre_Science_Fiction": 0,
                "genre_TV_Movie": 0,
            }
            for i in range(6)
        ],
        columns=sample_model_info["features"],
    )
    clf_pipe.fit(x_df, np.array([0, 1, 2, 0, 1, 2]))
    joblib.dump(clf_pipe, settings.model_dir / "hot_model_final_director_history.pkl")

    with pytest.raises(ArtifactLoadError, match="binary classes"):
        load_and_validate_artifacts(settings)


@pytest.mark.parametrize(
    ("mutator", "expected_error"),
    [
        (
            lambda s: s["valid_values"].__setitem__("runtime_range", [float("nan"), 100]),
            "finite, positive, and ascending",
        ),
        (
            lambda s: s["valid_values"].__setitem__("budget_adj_range_usd", [1000.0, float("inf")]),
            "finite, positive, and ascending",
        ),
        (
            lambda s: s["valid_values"].__setitem__("runtime_range", [300, 100]),
            "finite, positive, and ascending",
        ),
        (
            lambda s: s["valid_values"].__setitem__("runtime_range", [True, 100]),
            "two-element numeric list",
        ),
        (
            lambda s: s["valid_values"].__setitem__("release_month", [1, 13]),
            "integers between 1 and 12",
        ),
        (
            lambda s: s["valid_values"].__setitem__("release_month", [1, 1]),
            "duplicate entries",
        ),
        (
            lambda s: s["valid_values"].__setitem__("companies", ["Warner Bros.", 123, "other"]),
            "non-empty list of non-empty strings",
        ),
        (
            lambda s: s["valid_values"].__setitem__("genres", ["Sci-Fi", "Sci Fi"]),
            "colliding feature column names",
        ),
        (
            lambda s: s.__setitem__("notes", [123]),
            "list of strings",
        ),
    ],
)
def test_load_artifacts_rejects_malformed_schema_metadata(
    mutator: Any,
    expected_error: str,
    tmp_path: Path,
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
) -> None:
    mutated_schema = copy.deepcopy(sample_schema)
    mutator(mutated_schema)
    settings = _write_valid_artifact_bundle(
        tmp_path, mutated_schema, sample_model_info, sample_history_df
    )
    with pytest.raises(ArtifactLoadError, match=expected_error):
        load_and_validate_artifacts(settings)
