"""Input for a labeled training example."""

from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator

from app.schemas.prediction import PredictionRequest


class TrainingMovie(PredictionRequest):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    release_year: int = Field(strict=True, ge=1, le=9999)
    runtime: int = Field(strict=True, gt=0, le=2147483647)
    revenue_adj: float = Field(strict=True, gt=0, allow_inf_nan=False)
    request_id: UUID | None = None

    @field_validator("title", "company", "director", "actor")
    @classmethod
    def reject_null_bytes(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Text must not contain null bytes.")
        return value
