"""Model inference service coordinating feature building and dual-model predictions."""

import math
from typing import Any

import numpy as np
import pandas as pd

from app.ml.feature_builder import FeatureBuilder
from app.schemas.prediction import PredictionRequest, PredictionResponse
from app.services.director_history_service import DirectorHistoryService


class InferenceIntegrityError(RuntimeError):
    """Raised when loaded model outputs violate expected contract or numerical invariants."""


class PredictionService:
    """Runs independent regression and classification inference on shared features."""

    def __init__(
        self,
        revenue_model: Any,
        hot_model: Any,
        feature_builder: FeatureBuilder,
        director_history: DirectorHistoryService,
    ) -> None:
        self.revenue_model = revenue_model
        self.hot_model = hot_model
        self.feature_builder = feature_builder
        self.director_history = director_history

    def predict(self, request: PredictionRequest) -> PredictionResponse:
        """Build features from request and run independent revenue and hot predictions."""
        history_stats = self.director_history.get_history(
            director=request.director,
            release_year=request.release_year,
        )
        features = self.feature_builder.build_features(request, history_stats)
        return self.predict_from_features(features)

    def predict_from_features(self, features: pd.DataFrame) -> PredictionResponse:
        """Execute independent regression and classification on a prepared feature DataFrame."""
        predicted_revenue = self._predict_revenue(features)
        is_hot, hot_probability = self._predict_hot(features)
        return PredictionResponse(
            predicted_revenue=predicted_revenue,
            hot_probability=hot_probability,
            is_hot=is_hot,
        )

    def _predict_revenue(self, features: pd.DataFrame) -> float:
        """Predict revenue on log_revenue_adj scale and apply expm1 exactly once."""
        raw_preds = self.revenue_model.predict(features)
        if len(raw_preds) != 1:
            raise InferenceIntegrityError(
                f"Expected 1 revenue prediction, got {len(raw_preds)}."
            )
        log_revenue = float(raw_preds[0])
        if not math.isfinite(log_revenue):
            raise InferenceIntegrityError(
                f"Revenue model returned non-finite log prediction: {log_revenue}."
            )

        try:
            predicted_revenue = float(np.expm1(log_revenue))
        except OverflowError as exc:
            raise InferenceIntegrityError("Revenue expm1 transformation overflowed.") from exc

        if not math.isfinite(predicted_revenue) or predicted_revenue < 0.0:
            raise InferenceIntegrityError(
                f"Predicted revenue must be finite and non-negative, got {predicted_revenue}."
            )
        return predicted_revenue

    def _predict_hot(self, features: pd.DataFrame) -> tuple[bool, float]:
        """Predict binary hot label and extract class-1 probability using classes_."""
        raw_labels = self.hot_model.predict(features)
        if len(raw_labels) != 1:
            raise InferenceIntegrityError(
                f"Expected 1 classification label, got {len(raw_labels)}."
            )
        raw_label = raw_labels[0]
        label_int = self._validate_binary_label(raw_label)

        classes = getattr(self.hot_model, "classes_", None)
        if classes is None:
            raise InferenceIntegrityError("Hot model does not expose 'classes_'.")
        class_list = list(classes)
        if len(class_list) != 2 or set(class_list) != {0, 1}:
            raise InferenceIntegrityError(
                f"Hot model classes_ must be binary {{0, 1}}, got {class_list}."
            )

        raw_proba = self.hot_model.predict_proba(features)
        if len(raw_proba) != 1:
            raise InferenceIntegrityError(
                f"Expected 1 probability row, got {len(raw_proba)}."
            )
        proba_row = raw_proba[0]
        if len(proba_row) != len(class_list):
            raise InferenceIntegrityError(
                f"Probability vector length {len(proba_row)} does not match classes_ length {len(class_list)}."
            )

        validated_probs: list[float] = []
        for prob in proba_row:
            prob_float = float(prob)
            if not math.isfinite(prob_float) or prob_float < 0.0 or prob_float > 1.0:
                raise InferenceIntegrityError(
                    f"Classification probability out of valid [0, 1] range: {prob_float}."
                )
            validated_probs.append(prob_float)

        positive_index = class_list.index(1)
        hot_probability = validated_probs[positive_index]
        return (label_int == 1), hot_probability

    @staticmethod
    def _validate_binary_label(raw_label: Any) -> int:
        """Ensure predicted classification label is strictly binary 0 or 1."""
        if isinstance(raw_label, (bool, np.bool_)):
            raise InferenceIntegrityError(
                f"Hot label must be binary integer 0 or 1, got bool {raw_label!r}."
            )
        if isinstance(raw_label, (int, np.integer)):
            val = int(raw_label)
            if val in (0, 1):
                return val
        elif isinstance(raw_label, (float, np.floating)):
            val_float = float(raw_label)
            if math.isfinite(val_float) and val_float in (0.0, 1.0):
                return int(val_float)
        raise InferenceIntegrityError(
            f"Hot label must be binary 0 or 1, got {raw_label!r}."
        )
