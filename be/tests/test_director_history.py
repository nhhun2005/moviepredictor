"""Unit tests for DirectorHistoryService calculations and dataset validation."""

import math
from pathlib import Path

import pandas as pd
import pytest

from app.services.director_history_service import (
    DatasetValidationError,
    DirectorHistoryService,
)


def test_director_history_fallback_mean_uses_only_train_split(sample_history_df: pd.DataFrame) -> None:
    service = DirectorHistoryService(sample_history_df)
    expected_train_mean = float(
        sample_history_df.loc[sample_history_df["split"] == "train", "log_revenue_adj"].mean()
    )
    assert math.isclose(service.prior_mean_default, expected_train_mean, rel_tol=1e-12)


def test_director_history_includes_all_eligible_splits_and_excludes_same_and_future_years(
    sample_history_df: pd.DataFrame,
) -> None:
    service = DirectorHistoryService(sample_history_df)

    # Prior to 2015: Christopher Nolan has 2005 (train), 2008 (train), and 2013 (test)
    stats_2015 = service.get_history("Christopher Nolan", 2015)
    assert stats_2015.dir_prior_n == 3
    assert math.isclose(stats_2015.dir_prior_mean_logrev, (19.0 + 20.0 + 21.0) / 3.0, rel_tol=1e-12)

    # Prior to 2013: excludes same-year 2013 row
    stats_2013 = service.get_history("Christopher Nolan", 2013)
    assert stats_2013.dir_prior_n == 2
    assert math.isclose(stats_2013.dir_prior_mean_logrev, 19.5, rel_tol=1e-12)

    # Prior to 2005: no earlier rows -> fallback mean
    stats_2005 = service.get_history("Christopher Nolan", 2005)
    assert stats_2005.dir_prior_n == 0
    assert math.isclose(stats_2005.dir_prior_mean_logrev, service.prior_mean_default, rel_tol=1e-12)


def test_director_history_uses_original_director_name_not_director_top(
    sample_history_df: pd.DataFrame,
) -> None:
    service = DirectorHistoryService(sample_history_df)
    # "Indie Director" is outside top-N schema vocab ("other") yet has historical rows
    stats = service.get_history("Indie Director", 2015)
    assert stats.dir_prior_n == 2
    assert math.isclose(stats.dir_prior_mean_logrev, 16.0, rel_tol=1e-12)


def test_director_history_unknown_and_unseen_directors_use_fallback(
    sample_history_df: pd.DataFrame,
) -> None:
    service = DirectorHistoryService(sample_history_df)

    unknown_stats = service.get_history("unknown", 2020)
    assert unknown_stats.dir_prior_n == 0
    assert math.isclose(unknown_stats.dir_prior_mean_logrev, service.prior_mean_default, rel_tol=1e-12)

    unseen_stats = service.get_history("Never Seen Before", 2020)
    assert unseen_stats.dir_prior_n == 0
    assert math.isclose(unseen_stats.dir_prior_mean_logrev, service.prior_mean_default, rel_tol=1e-12)

    assert "unknown" not in service.historical_directors
    assert "Indie Director" in service.historical_directors


def test_director_history_rejects_invalid_datasets(tmp_path: Path) -> None:
    # Missing file
    with pytest.raises(DatasetValidationError, match="not found"):
        DirectorHistoryService.from_csv(tmp_path / "missing.csv")

    # Missing columns
    with pytest.raises(DatasetValidationError, match="missing required columns"):
        DirectorHistoryService(pd.DataFrame([{"director_main": "A"}]))

    # Empty train split
    no_train = pd.DataFrame(
        [{"director_main": "A", "release_year": 2010, "log_revenue_adj": 15.0, "split": "test"}]
    )
    with pytest.raises(DatasetValidationError, match="training split"):
        DirectorHistoryService(no_train)

    # Fractional release_year
    fractional_year = pd.DataFrame(
        [{"director_main": "A", "release_year": 2010.5, "log_revenue_adj": 15.0, "split": "train"}]
    )
    with pytest.raises(DatasetValidationError, match="positive integers"):
        DirectorHistoryService(fractional_year)

    # Non-positive release_year
    zero_year = pd.DataFrame(
        [{"director_main": "A", "release_year": 0, "log_revenue_adj": 15.0, "split": "train"}]
    )
    with pytest.raises(DatasetValidationError, match="positive integers"):
        DirectorHistoryService(zero_year)

    # Non-finite log_revenue_adj
    inf_rev = pd.DataFrame(
        [{"director_main": "A", "release_year": 2010, "log_revenue_adj": float("inf"), "split": "train"}]
    )
    with pytest.raises(DatasetValidationError, match="finite"):
        DirectorHistoryService(inf_rev)
