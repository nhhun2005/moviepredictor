"""Real-model integration tests verifying end-to-end artifacts, features, and API inference."""

import json
import math

from fastapi.testclient import TestClient
import joblib
import numpy as np
import pandas as pd
import pytest

from app.config import Settings
from app.main import create_app
from app.ml.feature_builder import FeatureBuilder
from app.schemas.prediction import PredictionRequest
from app.services.director_history_service import DirectorHistoryService


def _reconstruct_features_independently(
    row: pd.Series,
    raw_df: pd.DataFrame,
    schema: dict,
    model_info: dict,
) -> pd.DataFrame:
    """Independently build the 28-feature row from raw CSV data without app helpers."""
    companies = set(schema["valid_values"]["companies"])
    directors = set(schema["valid_values"]["directors"])
    actors = set(schema["valid_values"]["actors"])

    company_val = str(row["company_main"]).strip()
    director_val = str(row["director_main"]).strip()
    actor_val = str(row["actor_lead"]).strip()
    release_year = int(row["release_year"])

    prior_mean_default = float(raw_df.loc[raw_df["split"] == "train", "log_revenue_adj"].mean())
    hist = raw_df.loc[
        (raw_df["director_main"] == director_val)
        & (raw_df["director_main"] != "unknown")
        & (raw_df["release_year"] < release_year)
    ]
    dir_prior_n = len(hist)
    dir_prior_mean_logrev = (
        float(hist["log_revenue_adj"].mean()) if not hist.empty else prior_mean_default
    )

    selected_genres = {g.strip() for g in str(row["genres_str"]).split("|") if g.strip()}
    feature_row: dict = {
        "company_top": company_val if company_val in companies else "other",
        "director_top": director_val if director_val in directors else "other",
        "actor_top": actor_val if actor_val in actors else "other",
        "release_month": int(row["release_month"]),
        "log_budget_adj": float(np.log1p(float(row["budget_adj"]))),
        "runtime": int(row["runtime"]),
        "dir_prior_n": dir_prior_n,
        "dir_prior_mean_logrev": dir_prior_mean_logrev,
    }
    for genre in schema["valid_values"]["genres"]:
        col = "genre_" + genre.replace(" ", "_").replace("-", "_")
        feature_row[col] = 1 if genre in selected_genres else 0

    return pd.DataFrame([feature_row], columns=model_info["features"])


def test_real_models_api_matches_direct_joblib_inference_and_historical_rows(
    real_settings: Settings,
) -> None:
    model_dir = real_settings.model_dir
    dataset_path = real_settings.dataset_path

    schema = json.loads((model_dir / "schema.json").read_text(encoding="utf-8"))
    model_info = json.loads(
        (model_dir / f"model_info_{real_settings.model_tag}.json").read_text(encoding="utf-8")
    )
    direct_rev_model = joblib.load(
        model_dir / f"revenue_model_final_{real_settings.model_tag}.pkl"
    )
    direct_hot_model = joblib.load(
        model_dir / f"hot_model_final_{real_settings.model_tag}.pkl"
    )

    raw_df = pd.read_csv(dataset_path)
    # Pick diverse real dataset rows: a 2015 test row (non-top-N director with prior history),
    # a top-N director row, and a row with non-trivial genres.
    test_rows = raw_df.loc[raw_df["split"] == "test"].head(3)
    train_rows = raw_df.loc[
        (raw_df["split"] == "train") & (raw_df["director_main"] == "Christopher Nolan")
    ].head(1)
    sample_rows = pd.concat([test_rows, train_rows], ignore_index=True)
    assert len(sample_rows) >= 3

    feature_builder = FeatureBuilder(schema=schema, model_info=model_info)
    history_service = DirectorHistoryService.from_csv(dataset_path)

    with TestClient(create_app(real_settings)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200
        assert client.get("/docs").status_code == 200

        metadata_resp = client.get("/api/v1/metadata")
        assert metadata_resp.status_code == 200
        metadata_json = metadata_resp.json()
        assert metadata_json["budget_currency"] == "USD"
        assert metadata_json["budget_reference_year"] == 2010
        assert "unknown" not in metadata_json["directors"]
        assert "other" in metadata_json["directors"]
        assert "Colin Trevorrow" in metadata_json["directors"]

        for _, row in sample_rows.iterrows():
            genres_list = [g.strip() for g in str(row["genres_str"]).split("|") if g.strip()]
            payload = {
                "company": str(row["company_main"]),
                "director": str(row["director_main"]),
                "actor": str(row["actor_lead"]),
                "budget_adj": float(row["budget_adj"]),
                "runtime": int(row["runtime"]),
                "release_month": int(row["release_month"]),
                "release_year": int(row["release_year"]),
                "genres": genres_list,
            }

            # 1. Independently reconstruct all 28 features from raw CSV row
            expected_df = _reconstruct_features_independently(row, raw_df, schema, model_info)

            # 2. Verify backend FeatureBuilder + DirectorHistoryService match reconstruction
            req = PredictionRequest(**payload)
            hist_stats = history_service.get_history(req.director, req.release_year)
            built_df = feature_builder.build_features(req, hist_stats)

            assert list(built_df.columns) == list(expected_df.columns)
            assert int(built_df.iloc[0]["dir_prior_n"]) == int(expected_df.iloc[0]["dir_prior_n"])
            assert math.isclose(
                float(built_df.iloc[0]["dir_prior_mean_logrev"]),
                float(expected_df.iloc[0]["dir_prior_mean_logrev"]),
                rel_tol=1e-12,
            )

            # 3. Compare the 26 base schema columns to the cleaned historical CSV row
            for col in schema["feature_columns"]:
                if col == "log_budget_adj":
                    # CSV budget_adj is rounded in movies_clean.csv, so log1p is approximate
                    assert float(built_df.iloc[0][col]) == pytest.approx(
                        float(row[col]), rel=1e-5, abs=1e-4
                    )
                else:
                    assert built_df.iloc[0][col] == row[col]

            # 4. Run direct joblib inference
            direct_log_rev = float(direct_rev_model.predict(expected_df)[0])
            direct_revenue = float(np.expm1(direct_log_rev))
            direct_hot_label = int(direct_hot_model.predict(expected_df)[0])
            pos_idx = list(direct_hot_model.classes_).index(1)
            direct_hot_prob = float(direct_hot_model.predict_proba(expected_df)[0][pos_idx])

            # 5. Run API inference and compare to direct model output
            api_resp = client.post("/api/v1/predictions", json=payload)
            assert api_resp.status_code == 200
            api_body = api_resp.json()

            assert math.isfinite(api_body["predicted_revenue"])
            assert api_body["predicted_revenue"] >= 0.0
            assert 0.0 <= api_body["hot_probability"] <= 1.0
            assert isinstance(api_body["is_hot"], bool)
            assert direct_hot_label in (0, 1)

            assert math.isclose(api_body["predicted_revenue"], direct_revenue, rel_tol=1e-9)
            assert math.isclose(api_body["hot_probability"], direct_hot_prob, rel_tol=1e-9)
            assert api_body["is_hot"] == (direct_hot_label == 1)


def test_real_api_allows_values_outside_observed_training_ranges_and_rejects_invalid_genre(
    real_settings: Settings,
) -> None:
    with TestClient(create_app(real_settings)) as client:
        # Runtime 400 (> observed max 338) and budget 600M (> observed max 425M) are valid
        resp_ok = client.post(
            "/api/v1/predictions",
            json={
                "company": "Warner Bros.",
                "director": "Christopher Nolan",
                "actor": "Christian Bale",
                "budget_adj": 600_000_000.0,
                "runtime": 400,
                "release_month": 6,
                "release_year": 2027,
                "genres": ["Action", "Adventure"],
            },
        )
        assert resp_ok.status_code == 200

        # Unsupported genre returns 422
        resp_bad_genre = client.post(
            "/api/v1/predictions",
            json={
                "company": "Warner Bros.",
                "director": "Christopher Nolan",
                "actor": "Christian Bale",
                "budget_adj": 150_000_000.0,
                "runtime": 120,
                "release_month": 6,
                "release_year": 2027,
                "genres": ["NonExistentGenre"],
            },
        )
        assert resp_bad_genre.status_code == 422
