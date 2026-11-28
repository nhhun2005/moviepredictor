"""Pydantic models for prediction API, metadata, and health endpoints."""

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator


def _validate_non_empty_string(value: Any, field_name: str) -> str:
    """Validate that input is a string and non-empty after stripping whitespace."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    return cleaned


class PredictionRequest(BaseModel):
    """Input payload for movie revenue and hot-status prediction."""

    model_config = ConfigDict(extra="forbid")

    company: str
    director: str
    actor: str
    budget_adj: float
    runtime: StrictInt = Field(gt=0)
    release_month: StrictInt = Field(ge=1, le=12)
    release_year: StrictInt = Field(gt=0)
    genres: list[str] = Field(min_length=1)

    @field_validator("company", mode="before")
    @classmethod
    def validate_company(cls, value: Any) -> str:
        """Strip and require a non-empty company string."""
        return _validate_non_empty_string(value, "company")

    @field_validator("director", mode="before")
    @classmethod
    def validate_director(cls, value: Any) -> str:
        """Strip and require a non-empty director string."""
        return _validate_non_empty_string(value, "director")

    @field_validator("actor", mode="before")
    @classmethod
    def validate_actor(cls, value: Any) -> str:
        """Strip and require a non-empty actor string."""
        return _validate_non_empty_string(value, "actor")

    @field_validator("budget_adj", mode="before")
    @classmethod
    def reject_bool_and_non_numeric_budget(cls, value: Any) -> float:
        """Reject booleans and non-numeric values before float coercion."""
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("budget_adj must be a finite number greater than 0.")
        try:
            numeric_value = float(value)
        except OverflowError as exc:
            raise ValueError("budget_adj must be a finite number greater than 0.") from exc
        if not math.isfinite(numeric_value) or numeric_value <= 0:
            raise ValueError("budget_adj must be finite and greater than 0.")
        return numeric_value

    @field_validator("genres", mode="before")
    @classmethod
    def validate_genres_list(cls, value: Any) -> list[str]:
        """Validate genres is a non-empty list of non-empty strings and deduplicate preserving order."""
        if not isinstance(value, list):
            raise ValueError("genres must be a list of genre strings.")
        if not value:
            raise ValueError("genres must contain at least one supported genre.")
        cleaned: list[str] = []
        for item in value:
            cleaned.append(_validate_non_empty_string(item, "genre"))
        return list(dict.fromkeys(cleaned))


class PredictionResponse(BaseModel):
    """Output payload containing independent regression and classification results."""

    predicted_revenue: float
    hot_probability: float
    is_hot: bool


class NumericRange(BaseModel):
    """Observed numeric range from training schema metadata."""

    min: float
    max: float


class MetadataResponse(BaseModel):
    """Vocabulary, ranges, and model context exposed for frontend clients."""

    companies: list[str]
    directors: list[str]
    actors: list[str]
    genres: list[str]
    release_months: list[int]
    runtime_range: NumericRange
    budget_adj_range_usd: NumericRange
    budget_currency: str
    budget_reference_year: int
    hot_definition: str
    ranges_are_observed_only: bool = True
    notes: list[str] = Field(default_factory=list)


class HealthResponse(BaseModel):
    """Liveness probe response."""

    status: str


class ReadinessResponse(BaseModel):
    """Readiness probe response."""

    status: str
    detail: str | None = None
