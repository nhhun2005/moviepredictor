"""Director historical statistics lookup based on the cleaned movie dataset."""

from dataclasses import dataclass
import math
from pathlib import Path

import numpy as np
import pandas as pd


REQUIRED_HISTORY_COLUMNS = [
    "director_main",
    "release_year",
    "log_revenue_adj",
    "split",
]


class DatasetValidationError(RuntimeError):
    """Raised when the historical dataset is missing, unreadable, or invalid."""


@dataclass(frozen=True)
class DirectorHistoryStats:
    """Historical features computed for a director prior to a movie release year."""

    dir_prior_n: int
    dir_prior_mean_logrev: float


class DirectorHistoryService:
    """Computes prior movie count and mean log revenue for a given director."""

    def __init__(self, history_df: pd.DataFrame) -> None:
        self._validate_dataframe(history_df)
        self._df = history_df.copy()
        self._df["director_main"] = self._df["director_main"].astype(str).str.strip()
        self._df["split"] = self._df["split"].astype(str).str.strip()
        self._df["release_year"] = self._df["release_year"].astype(int)
        self._df["log_revenue_adj"] = self._df["log_revenue_adj"].astype(float)

        train_logrev = self._df.loc[self._df["split"] == "train", "log_revenue_adj"]
        if train_logrev.empty:
            raise DatasetValidationError(
                "Dataset training split ('split == \"train\"') is empty; cannot compute fallback mean."
            )

        self.prior_mean_default: float = float(train_logrev.mean())
        if not math.isfinite(self.prior_mean_default):
            raise DatasetValidationError("Computed training fallback mean is not finite.")

        self.historical_directors: list[str] = sorted(
            {
                director
                for director in self._df["director_main"].unique().tolist()
                if director != "unknown"
            }
        )

    @staticmethod
    def _validate_dataframe(df: pd.DataFrame) -> None:
        """Validate required columns, types, finiteness, and training split integrity."""
        missing_cols = [col for col in REQUIRED_HISTORY_COLUMNS if col not in df.columns]
        if missing_cols:
            raise DatasetValidationError(
                f"Dataset is missing required columns: {missing_cols}"
            )
        if df.empty:
            raise DatasetValidationError("Dataset contains zero rows.")

        for col in REQUIRED_HISTORY_COLUMNS:
            if df[col].isna().any():
                raise DatasetValidationError(f"Dataset column '{col}' contains missing values.")

        # Validate director_main and split are non-empty strings
        for col in ("director_main", "split"):
            if not df[col].map(lambda v: isinstance(v, str) and bool(v.strip())).all():
                raise DatasetValidationError(
                    f"Dataset column '{col}' must contain only non-empty strings."
                )

        # Validate release_year is numeric, finite, positive, and integral
        year_series = df["release_year"]
        if pd.api.types.is_bool_dtype(year_series) or not pd.api.types.is_numeric_dtype(year_series):
            raise DatasetValidationError("Dataset column 'release_year' must be numeric.")
        year_values = year_series.to_numpy(dtype=float)
        if not np.isfinite(year_values).all():
            raise DatasetValidationError("Dataset column 'release_year' must be finite.")
        if (year_values <= 0).any() or not np.equal(np.mod(year_values, 1), 0).all():
            raise DatasetValidationError(
                "Dataset column 'release_year' must contain positive integers."
            )

        # Validate log_revenue_adj is numeric and finite
        rev_series = df["log_revenue_adj"]
        if pd.api.types.is_bool_dtype(rev_series) or not pd.api.types.is_numeric_dtype(rev_series):
            raise DatasetValidationError("Dataset column 'log_revenue_adj' must be numeric.")
        rev_values = rev_series.to_numpy(dtype=float)
        if not np.isfinite(rev_values).all():
            raise DatasetValidationError("Dataset column 'log_revenue_adj' must be finite.")

    @classmethod
    def from_csv(cls, dataset_path: Path) -> "DirectorHistoryService":
        """Load only the four required columns from CSV and validate dataset integrity."""
        if not dataset_path.is_file():
            raise DatasetValidationError(f"Dataset file not found: {dataset_path}")
        try:
            df = pd.read_csv(dataset_path, usecols=REQUIRED_HISTORY_COLUMNS)
        except Exception as exc:
            raise DatasetValidationError(
                f"Failed to read required columns from dataset '{dataset_path}': {exc}"
            ) from exc
        return cls(df)

    def get_history(self, director: str, release_year: int) -> DirectorHistoryStats:
        """Compute dir_prior_n and dir_prior_mean_logrev using strictly earlier movies across all splits."""
        clean_director = director.strip()
        history = self._df.loc[
            (self._df["director_main"] == clean_director)
            & (self._df["director_main"] != "unknown")
            & (self._df["release_year"] < release_year)
        ]
        dir_prior_n = len(history)
        dir_prior_mean_logrev = (
            float(history["log_revenue_adj"].mean())
            if not history.empty
            else float(self.prior_mean_default)
        )
        return DirectorHistoryStats(
            dir_prior_n=dir_prior_n,
            dir_prior_mean_logrev=dir_prior_mean_logrev,
        )
