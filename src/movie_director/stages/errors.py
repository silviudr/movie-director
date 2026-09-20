"""Stage-level faults."""

from __future__ import annotations

from movie_director.pipeline.errors import PipelineError

__all__ = ["DirectorError", "StageError"]


class StageError(PipelineError):
    """Base class for faults raised by a stage's own logic."""


class DirectorError(StageError):
    """The model never produced a usable breakdown, even after re-asking."""

    def __init__(self, attempts: int, last_feedback: str) -> None:
        self.attempts = attempts
        self.last_feedback = last_feedback
        super().__init__(
            f"the director did not return a valid breakdown after {attempts} attempt(s). "
            f"Last problem: {last_feedback}"
        )
