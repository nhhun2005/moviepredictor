"""Unit tests for PredictionService and FastAPI endpoint behaviors."""

import json
import math
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd
import pytest

from app.main import create_app
from app.ml.feature_builder import FeatureBuilder
from app.ml.model_loader import LoadedArtifacts
from app.schemas.prediction import MetadataResponse, NumericRange, PredictionRequest
from app.services.director_history_service import DirectorHistoryService
from app.services.prediction_service import InferenceIntegrityError, PredictionService


class _FakeRevenueModel:
    def __init__(self, value: float = 19.0, raise_exc: Exception | None = None) -> None:
        self.value = value
        self.raise_exc = raise_exc
        self.calls = 0

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        self.calls += 1
        if self.raise_exc is not None:
            raise self.raise_exc
        return np.array([self.value], dtype=float)


class _FakeHotModel:
    def __init__(
        self,
        classes: list[int] | None = None,
        label: Any = 1,
        proba: list[float] | None = None,
        raise_exc: Exception | None = None,
    ) -> None:
        self.classes_ = np.array([0, 1] if classes is None else classes)
        self.label = label
        self.proba = [0.2, 0.8] if proba is None else proba
        self.raise_exc = raise_exc
        self.calls = 0

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        self.calls += 1
        if self.raise_exc is not None:
            raise self.raise_exc
        return np.array([self.label])

    def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
        if self.raise_exc is not None:
            raise self.raise_exc
        return np.array([self.proba], dtype=float)


def _make_sample_request() -> PredictionRequest:
    return PredictionRequest(
        company="Warner Bros.",
        director="Christopher Nolan",
        actor="Christian Bale",
        budget_adj=150_000_000.0,
        runtime=120,
        release_month=6,
        release_year=2027,
        genres=["Action"],
    )


def _make_test_app_with_mocks(
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
    revenue_model: Any,
    hot_model: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    feature_builder = FeatureBuilder(schema=sample_schema, model_info=sample_model_info)
    director_history = DirectorHistoryService(sample_history_df)
    metadata = MetadataResponse(
        companies=sample_schema["valid_values"]["companies"],
        directors=["Christopher Nolan", "Indie Director", "Steven Spielberg", "other"],
        actors=sample_schema["valid_values"]["actors"],
        genres=sample_schema["valid_values"]["genres"],
        release_months=sample_schema["valid_values"]["release_month"],
        runtime_range=NumericRange(min=26, max=338),
        budget_adj_range_usd=NumericRange(min=6310.011496, max=425000000.0),
        budget_currency="USD",
        budget_reference_year=2010,
        hot_definition=sample_schema["task"]["hot_definition"],
        notes=sample_schema["notes"],
    )
    fake_artifacts = LoadedArtifacts(
        revenue_model=revenue_model,
        hot_model=hot_model,
        model_info=sample_model_info,
        schema=sample_schema,
        director_history=director_history,
        feature_builder=feature_builder,
        metadata=metadata,
    )
    monkeypatch.setattr("app.main.load_and_validate_artifacts", lambda _settings: fake_artifacts)
    return TestClient(create_app())


def test_prediction_service_applies_expm1_once_and_extracts_reverse_ordered_classes(
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
) -> None:
    builder = FeatureBuilder(schema=sample_schema, model_info=sample_model_info)
    history = DirectorHistoryService(sample_history_df)

    # Reverse ordering: classes_ = [1, 0], so class 1 probability is at index 0!
    rev_model = _FakeRevenueModel(value=18.5)
    hot_model = _FakeHotModel(classes=[1, 0], label=1, proba=[0.83, 0.17])

    service = PredictionService(
        revenue_model=rev_model,
        hot_model=hot_model,
        feature_builder=builder,
        director_history=history,
    )
    result = service.predict(_make_sample_request())

    assert math.isclose(result.predicted_revenue, float(np.expm1(18.5)), rel_tol=1e-12)
    assert math.isclose(result.hot_probability, 0.83, rel_tol=1e-12)
    assert result.is_hot is True


def test_prediction_service_rejects_corrupt_model_outputs(
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
) -> None:
    builder = FeatureBuilder(schema=sample_schema, model_info=sample_model_info)
    history = DirectorHistoryService(sample_history_df)
    req = _make_sample_request()

    # Negative revenue after expm1 (log_revenue = -5.0 -> expm1 < 0)
    bad_rev = PredictionService(_FakeRevenueModel(value=-5.0), _FakeHotModel(), builder, history)
    with pytest.raises(InferenceIntegrityError, match="non-negative"):
        bad_rev.predict(req)

    # Probability out of [0, 1]
    bad_prob = PredictionService(
        _FakeRevenueModel(value=18.0),
        _FakeHotModel(classes=[0, 1], label=1, proba=[-0.1, 1.1]),
        builder,
        history,
    )
    with pytest.raises(InferenceIntegrityError, match="\\[0, 1\\]"):
        bad_prob.predict(req)

    # Non-binary label
    bad_label = PredictionService(
        _FakeRevenueModel(value=18.0),
        _FakeHotModel(classes=[0, 1], label=2, proba=[0.2, 0.8]),
        builder,
        history,
    )
    with pytest.raises(InferenceIntegrityError, match="binary"):
        bad_label.predict(req)


def test_api_health_ready_metadata_and_predictions_with_mocked_models(
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rev_model = _FakeRevenueModel(value=19.0)
    hot_model = _FakeHotModel(classes=[1, 0], label=0, proba=[0.12, 0.88])

    with _make_test_app_with_mocks(
        sample_schema, sample_model_info, sample_history_df, rev_model, hot_model, monkeypatch
    ) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/ready").status_code == 200
        assert client.get("/ready").json() == {"status": "ready", "detail": None}

        meta = client.get("/api/v1/metadata")
        assert meta.status_code == 200
        meta_json = meta.json()
        assert meta_json["budget_currency"] == "USD"
        assert meta_json["budget_reference_year"] == 2010
        assert "unknown" not in meta_json["directors"]
        assert "Indie Director" in meta_json["directors"]

        pred = client.post(
            "/api/v1/predictions",
            json={
                "company": "Warner Bros.",
                "director": "Christopher Nolan",
                "actor": "Christian Bale",
                "budget_adj": 150000000,
                "runtime": 120,
                "release_month": 6,
                "release_year": 2027,
                "genres": ["Action"],
            },
        )
        assert pred.status_code == 200
        body = pred.json()
        assert set(body.keys()) == {"predicted_revenue", "hot_probability", "is_hot"}
        assert math.isclose(body["hot_probability"], 0.12, rel_tol=1e-12)
        assert body["is_hot"] is False


def test_api_returns_422_for_unsupported_genre_and_strict_validation(
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _make_test_app_with_mocks(
        sample_schema,
        sample_model_info,
        sample_history_df,
        _FakeRevenueModel(),
        _FakeHotModel(),
        monkeypatch,
    ) as client:
        # Unsupported genre at runtime (not in sample_schema)
        resp = client.post(
            "/api/v1/predictions",
            json={
                "company": "Warner Bros.",
                "director": "Christopher Nolan",
                "actor": "Christian Bale",
                "budget_adj": 150000000,
                "runtime": 120,
                "release_month": 6,
                "release_year": 2027,
                "genres": ["Musical"],
            },
        )
        assert resp.status_code == 422

        # Boolean runtime rejected with 422
        resp_bool = client.post(
            "/api/v1/predictions",
            json={
                "company": "Warner Bros.",
                "director": "Christopher Nolan",
                "actor": "Christian Bale",
                "budget_adj": 150000000,
                "runtime": True,
                "release_month": 6,
                "release_year": 2027,
                "genres": ["Action"],
            },
        )
        assert resp_bool.status_code == 422


def test_api_returns_503_and_marks_unready_on_integrity_failure(
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _make_test_app_with_mocks(
        sample_schema,
        sample_model_info,
        sample_history_df,
        _FakeRevenueModel(value=float("nan")),
        _FakeHotModel(),
        monkeypatch,
    ) as client:
        assert client.get("/ready").status_code == 200
        resp = client.post(
            "/api/v1/predictions",
            json={
                "company": "Warner Bros.",
                "director": "Christopher Nolan",
                "actor": "Christian Bale",
                "budget_adj": 150000000,
                "runtime": 120,
                "release_month": 6,
                "release_year": 2027,
                "genres": ["Action"],
            },
        )
        assert resp.status_code == 503
        assert client.get("/ready").status_code == 503
        assert client.get("/api/v1/metadata").status_code == 503


def test_api_returns_generic_500_without_stack_trace_on_unexpected_error(
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = {
        "company": "Warner Bros.",
        "director": "Christopher Nolan",
        "actor": "Christian Bale",
        "budget_adj": 150000000,
        "runtime": 120,
        "release_month": 6,
        "release_year": 2027,
        "genres": ["Action"],
    }
    with _make_test_app_with_mocks(
        sample_schema,
        sample_model_info,
        sample_history_df,
        _FakeRevenueModel(raise_exc=RuntimeError("secret internal failure details")),
        _FakeHotModel(),
        monkeypatch,
    ) as client:
        assert client.get("/ready").status_code == 200
        resp = client.post("/api/v1/predictions", json=payload)
        assert resp.status_code == 500
        assert "secret internal failure details" not in resp.text
        assert "Traceback" not in resp.text
        assert resp.json() == {"detail": "Internal inference error."}
        assert "secret internal failure details" in caplog.text

        assert client.get("/health").status_code == 200
        ready_resp = client.get("/ready")
        assert ready_resp.status_code == 503
        assert "secret internal failure details" not in ready_resp.text
        assert client.post("/api/v1/predictions", json=payload).status_code == 503


@pytest.mark.parametrize(
    "overrides",
    [
        {"budget_adj": float("nan")},
        {"budget_adj": float("inf")},
        {"budget_adj": float("-inf")},
        {"runtime": float("nan")},
        {"release_month": float("inf")},
        {"release_year": float("-inf")},
        {"company": float("nan")},
        {"extra_field": float("nan")},
    ],
)
def test_api_returns_sanitized_422_for_nonfinite_raw_json_and_stays_ready(
    overrides: dict[str, Any],
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rev_model = _FakeRevenueModel()
    hot_model = _FakeHotModel()
    payload: dict[str, Any] = {
        "company": "Warner Bros.",
        "director": "Christopher Nolan",
        "actor": "Christian Bale",
        "budget_adj": 150000000,
        "runtime": 120,
        "release_month": 6,
        "release_year": 2027,
        "genres": ["Action"],
        **overrides,
    }
    raw_json = json.dumps(payload, allow_nan=True)

    with _make_test_app_with_mocks(
        sample_schema,
        sample_model_info,
        sample_history_df,
        rev_model,
        hot_model,
        monkeypatch,
    ) as client:
        resp = client.post(
            "/api/v1/predictions",
            content=raw_json,
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 422
        body = resp.json()
        assert isinstance(body.get("detail"), list) and body["detail"]
        for err in body["detail"]:
            assert set(err.keys()) == {"type", "loc", "msg"}
        assert rev_model.calls == 0
        assert hot_model.calls == 0
        assert client.get("/ready").status_code == 200


def test_api_returns_422_for_budget_adj_float_overflow(
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rev_model = _FakeRevenueModel()
    hot_model = _FakeHotModel()
    payload = {
        "company": "Warner Bros.",
        "director": "Christopher Nolan",
        "actor": "Christian Bale",
        "budget_adj": 10**400,
        "runtime": 120,
        "release_month": 6,
        "release_year": 2027,
        "genres": ["Action"],
    }
    raw_json = json.dumps(payload)

    with _make_test_app_with_mocks(
        sample_schema,
        sample_model_info,
        sample_history_df,
        rev_model,
        hot_model,
        monkeypatch,
    ) as client:
        resp = client.post(
            "/api/v1/predictions",
            content=raw_json,
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 422
        assert rev_model.calls == 0
        assert hot_model.calls == 0
        assert client.get("/ready").status_code == 200


def test_api_returns_503_when_lifespan_not_initialized(
    sample_schema: dict,
    sample_model_info: dict,
    sample_history_df: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Construct app without entering TestClient context (lifespan not run)
    app = create_app()
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/ready").status_code == 503
    assert client.get("/api/v1/metadata").status_code == 503
    resp = client.post(
        "/api/v1/predictions",
        json={
            "company": "Warner Bros.",
            "director": "Christopher Nolan",
            "actor": "Christian Bale",
            "budget_adj": 150000000,
            "runtime": 120,
            "release_month": 6,
            "release_year": 2027,
            "genres": ["Action"],
        },
    )
    assert resp.status_code == 503
