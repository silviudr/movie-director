"""A scene: an ordered run of shots, plus the source text they were derived from."""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from movie_director.schemas.shot import Shot

__all__ = ["Scene"]


class Scene(BaseModel):
    """An ordered collection of shots produced from one passage of script."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: Annotated[str, Field(min_length=1)]
    title: Annotated[str, Field(min_length=1)]
    source_text: str
    shots: tuple[Shot, ...] = ()

    @model_validator(mode="after")
    def _shot_indices_are_contiguous(self) -> Self:
        indices = [shot.index for shot in self.shots]
        expected = list(range(len(indices)))
        if indices != expected:
            msg = (
                f"shot indices must be unique and contiguous from 0; got {indices}, "
                f"expected {expected}. Gaps or repeats mean the director dropped or duplicated a "
                f"shot, which would silently reorder the cut."
            )
            raise ValueError(msg)
        return self

    @property
    def total_duration_seconds(self) -> float:
        return sum(shot.duration_seconds for shot in self.shots)
