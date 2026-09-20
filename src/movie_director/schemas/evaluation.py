"""The evaluator's verdict on a rendered take."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = ["CriterionScore", "EvaluationCriterion", "EvaluationReport"]


class EvaluationCriterion(StrEnum):
    """What a rendered take is judged on.

    Scores run 0.0-1.0 and higher is always better, including for the negative criteria: a
    `BURNED_IN_TEXT` score of 1.0 means no text was found on screen, which is the desired outcome.
    """

    CHARACTER_CONSISTENCY = "character_consistency"
    WARDROBE_CONSISTENCY = "wardrobe_consistency"
    LIGHTING_CONTINUITY = "lighting_continuity"
    VISUAL_ARTIFACTS = "visual_artifacts"
    BURNED_IN_TEXT = "burned_in_text"


class CriterionScore(BaseModel):
    """One criterion's score, with the reasoning that produced it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion: EvaluationCriterion
    score: Annotated[float, Field(ge=0.0, le=1.0)]
    comment: str = ""


class EvaluationReport(BaseModel):
    """The verdict on one take, and whether it clears the bar for acceptance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shot_id: Annotated[str, Field(min_length=1)]
    attempt: Annotated[int, Field(ge=1)]
    scores: tuple[CriterionScore, ...]
    threshold: Annotated[float, Field(ge=0.0, le=1.0)] = 0.7
    notes: str = ""

    @model_validator(mode="after")
    def _criteria_are_unique(self) -> Self:
        seen = [score.criterion for score in self.scores]
        duplicates = sorted({c for c in seen if seen.count(c) > 1})
        if duplicates:
            msg = (
                f"duplicate criteria in scores: {duplicates}. Each criterion must be judged once, "
                f"otherwise `passed` depends on which copy is read."
            )
            raise ValueError(msg)
        return self

    @property
    def failed_criteria(self) -> tuple[EvaluationCriterion, ...]:
        return tuple(s.criterion for s in self.scores if s.score < self.threshold)

    @property
    def passed(self) -> bool:
        return not self.failed_criteria
