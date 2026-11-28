"""Shared fixtures for backend unit and integration tests."""

import copy
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.config import BACKEND_ROOT, Settings


@pytest.fixture()
def sample_schema() -> dict[str, Any]:
    """Minimal valid schema matching the production schema structure."""
    return {
        "task": {
            "regression_target": "log_revenue_adj",
            "classification_target": "hot",
            "hot_definition": "revenue_adj top 25% within +-2 years",
        },
        "feature_columns": [
            "company_top",
            "director_top",
            "actor_top",
            "release_month",
            "log_budget_adj",
            "runtime",
            "genre_Action",
            "genre_Science_Fiction",
            "genre_TV_Movie",
        ],
        "genre_columns": [
            "genre_Action",
            "genre_Science_Fiction",
            "genre_TV_Movie",
        ],
        "valid_values": {
            "companies": ["Warner Bros.", "Universal Pictures", "other"],
            "directors": ["Christopher Nolan", "Steven Spielberg", "other"],
            "actors": ["Christian Bale", "Tom Hanks", "other"],
            "genres": ["Action", "Science Fiction", "TV Movie"],
            "release_month": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
            "runtime_range": [26, 338],
            "budget_adj_range_usd": [6310.011496, 425000000.0],
        },
        "notes": ["budget_adj is USD (2010 reference year)."],
    }


@pytest.fixture()
def sample_model_info() -> dict[str, Any]:
    """Minimal valid model_info matching sample_schema plus 2 history features."""
    return {
        "tag": "director_history",
        "features": [
            "company_top",
            "director_top",
            "actor_top",
            "release_month",
            "log_budget_adj",
            "runtime",
            "dir_prior_n",
            "dir_prior_mean_logrev",
            "genre_Action",
            "genre_Science_Fiction",
            "genre_TV_Movie",
        ],
        "best_regression": "RF",
        "best_classification": "RF",
    }


@pytest.fixture()
def sample_history_df() -> pd.DataFrame:
    """Synthetic 4-column history dataset covering train/test splits and unknown director."""
    return pd.DataFrame(
        [
            {"director_main": "Christopher Nolan", "release_year": 2005, "log_revenue_adj": 19.0, "split": "train"},
            {"director_main": "Christopher Nolan", "release_year": 2008, "log_revenue_adj": 20.0, "split": "train"},
            {"director_main": "Christopher Nolan", "release_year": 2013, "log_revenue_adj": 21.0, "split": "test"},
            {"director_main": "Indie Director", "release_year": 2010, "log_revenue_adj": 15.0, "split": "train"},
            {"director_main": "Indie Director", "release_year": 2014, "log_revenue_adj": 17.0, "split": "test"},
            {"director_main": "unknown", "release_year": 2001, "log_revenue_adj": 14.0, "split": "train"},
        ]
    )


def build_fitted_pipelines(features: list[str]) -> tuple[Pipeline, Pipeline]:
    """Build small fitted RF regression and classification pipelines for unit tests."""
    rows = []
    y_reg = []
    y_cls = []
    for idx in range(12):
        rows.append(
            {
                "company_top": "Warner Bros." if idx % 2 == 0 else "other",
                "director_top": "Christopher Nolan" if idx % 3 == 0 else "other",
                "actor_top": "Christian Bale" if idx % 2 == 0 else "other",
                "release_month": (idx % 12) + 1,
                "log_budget_adj": 15.0 + 0.3 * idx,
                "runtime": 90 + idx * 5,
                "dir_prior_n": idx % 4,
                "dir_prior_mean_logrev": 16.0 + 0.2 * idx,
                "genre_Action": 1 if idx % 2 == 0 else 0,
                "genre_Science_Fiction": 1 if idx % 3 == 0 else 0,
                "genre_TV_Movie": 0,
            }
        )
        y_reg.append(16.0 + 0.25 * idx)
        y_cls.append(1 if idx >= 6 else 0)

    x_df = pd.DataFrame(rows, columns=features)
    y_reg_arr = np.array(y_reg, dtype=float)
    y_cls_arr = np.array(y_cls, dtype=int)

    cat_cols = ["company_top", "director_top", "actor_top", "release_month"]
    num_cols = ["log_budget_adj", "runtime", "dir_prior_n", "dir_prior_mean_logrev"]

    reg_pre = ColumnTransformer(
        transformers=[
            ("cat", OneHotEncoder(handle_unknown="ignore"), cat_cols),
            ("num", StandardScaler(), num_cols),
        ],
        remainder="passthrough",
    )
    reg_pipe = Pipeline(
        steps=[
            ("pre", reg_pre),
            (
                "model",
                TransformedTargetRegressor(
                    regressor=RandomForestRegressor(n_estimators=5, random_state=42),
                    transformer=StandardScaler(),
                ),
            ),
        ]
    )
    reg_pipe.fit(x_df, y_reg_arr)

    clf_pre = ColumnTransformer(
        transformers=[
            ("cat", OneHotEncoder(handle_unknown="ignore"), cat_cols),
            ("num", StandardScaler(), num_cols),
        ],
        remainder="passthrough",
    )
    clf_pipe = Pipeline(
        steps=[
            ("pre", clf_pre),
            ("model", RandomForestClassifier(n_estimators=5, random_state=42)),
        ]
    )
    clf_pipe.fit(x_df, y_cls_arr)
    return reg_pipe, clf_pipe


@pytest.fixture()
def real_settings() -> Settings:
    """Settings pointing to actual production artifacts inside be/."""
    return Settings(
        app_env="test",
        model_dir=BACKEND_ROOT / "models",
        dataset_path=BACKEND_ROOT / "data" / "movies_clean.csv",
        model_tag="director_history",
    )


@pytest.fixture()
def schema_copy(sample_schema: dict[str, Any]) -> dict[str, Any]:
    """Deep copy helper for mutation tests."""
    return copy.deepcopy(sample_schema)
