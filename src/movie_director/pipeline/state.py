"""The per-shot state machine: its states, its legal edges, and its audit record.

These states describe one shot's journey from unstarted to accepted or failed. The Director (which
produces the shot list) and Post-Production (which consumes accepted renders) are run-level stages
and deliberately have no state here -- see the Phase 3 requirements. Keeping them out is what stops
this enum accreting states that only ever apply once per run.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "TERMINAL_STATES",
    "TRANSITIONS",
    "StageState",
    "TransitionRecord",
    "is_legal_transition",
]


class StageState(StrEnum):
    """Where a single shot currently is."""

    PENDING = "pending"
    BINDING_ASSETS = "binding_assets"
    GENERATING = "generating"
    EVALUATING = "evaluating"
    ACCEPTED = "accepted"
    FAILED = "failed"


TRANSITIONS: Final[dict[StageState, frozenset[StageState]]] = {
    StageState.PENDING: frozenset({StageState.BINDING_ASSETS, StageState.FAILED}),
    StageState.BINDING_ASSETS: frozenset({StageState.GENERATING, StageState.FAILED}),
    StageState.GENERATING: frozenset({StageState.EVALUATING, StageState.FAILED}),
    # EVALUATING -> GENERATING is the retry edge: a rejected take is re-rendered with a new seed.
    StageState.EVALUATING: frozenset(
        {StageState.ACCEPTED, StageState.GENERATING, StageState.FAILED}
    ),
    StageState.ACCEPTED: frozenset(),
    StageState.FAILED: frozenset(),
}

TERMINAL_STATES: Final[frozenset[StageState]] = frozenset(
    {state for state, successors in TRANSITIONS.items() if not successors}
)


def is_legal_transition(source: StageState, target: StageState) -> bool:
    """Whether a shot may move directly from `source` to `target`."""
    return target in TRANSITIONS[source]


class TransitionRecord(BaseModel):
    """One state change, kept so a finished run can be explained from its context alone."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: StageState
    target: StageState
    stage: str
    attempt: Annotated[int, Field(ge=1)]
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    detail: str = ""
