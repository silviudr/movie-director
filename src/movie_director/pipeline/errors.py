"""Pipeline failures, scoped so a log line identifies the shot and attempt that produced it."""

from __future__ import annotations

from movie_director.pipeline.state import StageState

__all__ = [
    "IllegalTransitionError",
    "PipelineError",
    "RetryExhaustedError",
    "StageExecutionError",
]


class PipelineError(Exception):
    """Base class for every pipeline fault."""


class IllegalTransitionError(PipelineError):
    """A shot was moved between states the transition table does not connect."""

    def __init__(self, source: StageState, target: StageState) -> None:
        self.source = source
        self.target = target
        super().__init__(
            f"illegal transition {source} -> {target}; "
            f"legal targets from {source} are {sorted(_legal_targets(source))}"
        )


def _legal_targets(source: StageState) -> set[str]:
    from movie_director.pipeline.state import TRANSITIONS

    return {str(state) for state in TRANSITIONS[source]}


class StageExecutionError(PipelineError):
    """A stage raised. The original exception is chained as `__cause__`."""

    def __init__(self, stage: str, shot_id: str, attempt: int, cause: BaseException) -> None:
        self.stage = stage
        self.shot_id = shot_id
        self.attempt = attempt
        self.cause = cause
        super().__init__(
            f"stage {stage!r} failed for shot {shot_id!r} on attempt {attempt}: "
            f"{type(cause).__name__}: {cause}"
        )


class RetryExhaustedError(PipelineError):
    """A shot was rejected on every permitted attempt."""

    def __init__(self, shot_id: str, attempts: int) -> None:
        self.shot_id = shot_id
        self.attempts = attempts
        super().__init__(
            f"shot {shot_id!r} was rejected on all {attempts} permitted attempt(s); "
            f"raise max_attempts or revisit the shot description"
        )
