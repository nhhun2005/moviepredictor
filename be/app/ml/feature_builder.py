"""Feature engineering for converting API requests into model input DataFrames."""

from typing import Any

import numpy as np
import pandas as pd

from app.schemas.prediction import PredictionRequest
from app.services.director_history_service import DirectorHistoryService, DirectorHistoryStats


class UnsupportedGenreError(ValueError):
    """Raised when one or more request genres are not in the model schema vocabulary."""


def genre_to_column_name(genre: str) -> str:
    """Convert a human-readable genre name to its training feature column name."""
    return "genre_" + genre.replace(" ", "_").replace("-", "_")


class FeatureBuilder:
    """Builds single-row DataFrames matching the exact trained pipeline feature contract."""

    def __init__(
        self,
        schema: dict[str, Any],
        model_info: dict[str, Any],
        director_history: DirectorHistoryService | None = None,
    ) -> None:
        self.director_history = director_history
        valid_values = schema.get("valid_values")
        if not isinstance(valid_values, dict):
            raise ValueError("Schema is missing 'valid_values' dictionary.")

        for vocab_key in ("companies", "directors", "actors", "genres"):
            items = valid_values.get(vocab_key)
            if not isinstance(items, list) or not items:
                raise ValueError(f"Schema 'valid_values.{vocab_key}' must be a non-empty list.")

        self.companies: set[str] = {str(v) for v in valid_values["companies"]}
        self.directors: set[str] = {str(v) for v in valid_values["directors"]}
        self.actors: set[str] = {str(v) for v in valid_values["actors"]}

        for vocab_name, vocab_set in (
            ("companies", self.companies),
            ("directors", self.directors),
            ("actors", self.actors),
        ):
            if "other" not in vocab_set:
                raise ValueError(f"Schema 'valid_values.{vocab_name}' must contain 'other'.")

        self.supported_genres: list[str] = [str(g) for g in valid_values["genres"]]
        self.supported_genres_set: set[str] = set(self.supported_genres)

        features = model_info.get("features")
        if not isinstance(features, list) or not features:
            raise ValueError("Model metadata 'features' must be a non-empty list.")
        self.features: list[str] = [str(f) for f in features]
        if len(set(self.features)) != len(self.features):
            raise ValueError("Model metadata 'features' contains duplicate feature names.")

        schema_genre_columns = schema.get("genre_columns")
        if not isinstance(schema_genre_columns, list) or not schema_genre_columns:
            raise ValueError("Schema 'genre_columns' must be a non-empty list.")

        self.genre_column_map: dict[str, str] = {
            genre: genre_to_column_name(genre) for genre in self.supported_genres
        }
        generated_genre_cols = list(self.genre_column_map.values())

        if set(generated_genre_cols) != set(schema_genre_columns):
            raise ValueError(
                "Generated genre columns do not match schema 'genre_columns': "
                f"generated={sorted(generated_genre_cols)}, "
                f"schema={sorted(schema_genre_columns)}"
            )

        model_genre_cols = [col for col in self.features if col.startswith("genre_")]
        if set(generated_genre_cols) != set(model_genre_cols):
            raise ValueError(
                "Generated genre columns do not match model metadata 'features': "
                f"generated={sorted(generated_genre_cols)}, "
                f"model={sorted(model_genre_cols)}"
            )

        self.genre_columns: list[str] = generated_genre_cols

    def validate_genres(self, genres: list[str]) -> list[str]:
        """Validate genres against loaded schema vocabulary and deduplicate preserving order."""
        if not genres:
            raise UnsupportedGenreError("At least one supported genre must be provided.")
        deduped = list(dict.fromkeys(g.strip() for g in genres if isinstance(g, str) and g.strip()))
        if not deduped:
            raise UnsupportedGenreError("At least one supported genre must be provided.")

        unsupported = [genre for genre in deduped if genre not in self.supported_genres_set]
        if unsupported:
            raise UnsupportedGenreError(
                f"Unsupported genre(s): {', '.join(unsupported)}. "
                f"Supported genres: {', '.join(self.supported_genres)}."
            )
        return deduped

    @staticmethod
    def map_categorical(value: str, vocab: set[str]) -> str:
        """Map known categorical vocabulary entries or fallback to 'other'."""
        cleaned = value.strip()
        return cleaned if cleaned in vocab else "other"

    def build_features(
        self,
        request: PredictionRequest,
        history_stats: DirectorHistoryStats | None = None,
    ) -> pd.DataFrame:
        """Transform a validated request and director history into a single-row DataFrame."""
        selected_genres = self.validate_genres(request.genres)
        selected_genre_cols = {self.genre_column_map[genre] for genre in selected_genres}

        if history_stats is None:
            if self.director_history is None:
                raise ValueError("DirectorHistoryService or explicit history_stats is required.")
            # Use the original name before mapping to the top-director vocabulary.
            history_stats = self.director_history.get_history(
                director=request.director, release_year=request.release_year
            )

        row: dict[str, Any] = {
            "company_top": self.map_categorical(request.company, self.companies),
            "director_top": self.map_categorical(request.director, self.directors),
            "actor_top": self.map_categorical(request.actor, self.actors),
            "release_month": int(request.release_month),
            "log_budget_adj": float(np.log1p(request.budget_adj)),
            "runtime": int(request.runtime),
            "dir_prior_n": int(history_stats.dir_prior_n),
            "dir_prior_mean_logrev": float(history_stats.dir_prior_mean_logrev),
        }

        for genre_col in self.genre_columns:
            row[genre_col] = 1 if genre_col in selected_genre_cols else 0

        missing_features = [col for col in self.features if col not in row]
        if missing_features:
            raise ValueError(
                f"FeatureBuilder failed to populate required model features: {missing_features}"
            )

        return pd.DataFrame([row], columns=self.features)
