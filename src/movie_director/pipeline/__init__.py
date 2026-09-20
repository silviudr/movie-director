"""The per-shot state machine and the runner that drives it."""

from movie_director.pipeline.context import ShotContext
from movie_director.pipeline.errors import (
    IllegalTransitionError,
    PipelineError,
    RetryExhaustedError,
    StageExecutionError,
)
from movie_director.pipeline.retry import RetryPolicy
from movie_director.pipeline.runner import Pipeline, RunReport
from movie_director.pipeline.stage import Stage
from movie_director.pipeline.state import (
    TERMINAL_STATES,
    TRANSITIONS,
    StageState,
    TransitionRecord,
    is_legal_transition,
)

__all__ = [
    "TERMINAL_STATES",
    "TRANSITIONS",
    "IllegalTransitionError",
    "Pipeline",
    "PipelineError",
    "RetryExhaustedError",
    "RetryPolicy",
    "RunReport",
    "ShotContext",
    "Stage",
    "StageExecutionError",
    "StageState",
    "TransitionRecord",
    "is_legal_transition",
]
