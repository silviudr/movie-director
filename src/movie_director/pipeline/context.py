"""Everything one shot has accumulated, carried immutably between stages."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from movie_director.pipeline.errors import IllegalTransitionError
from movie_director.pipeline.state import StageState, TransitionRecord, is_legal_transition
from movie_director.schemas import (
    EvaluationReport,
    RenderResult,
    ResolvedAsset,
    Shot,
    Take,
)

__all__ = ["ShotContext"]


class ShotContext(BaseModel):
    """A shot plus the artefacts produced for it so far.

    Frozen, like everything in `schemas`. Stages return a new context rather than mutating one, so
    the state that produced a rejected take still exists unaltered after a retry -- which is what
    makes "what did the generator actually see?" answerable.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    shot: Shot
    attempt: Annotated[int, Field(ge=1)] = 1
    seed: Annotated[int, Field(ge=0)] = 0
    state: StageState = StageState.PENDING

    asset_digests: dict[str, str] = Field(default_factory=dict)
    assets: tuple[ResolvedAsset, ...] = ()
    """The files themselves. The generator needs paths, not only hashes."""

    take: Take | None = None
    render: RenderResult | None = None
    evaluation: EvaluationReport | None = None

    history: tuple[TransitionRecord, ...] = ()

    @property
    def needs_retry(self) -> bool:
        """True when an evaluation is attached and did not clear the threshold.

        Rejection is data, not an exception: a stage signals it by attaching a failing report. That
        keeps genuine faults distinguishable from ordinary quality rejections in the history.
        """
        return self.evaluation is not None and not self.evaluation.passed

    def transition_to(self, state: StageState, *, stage: str, detail: str = "") -> ShotContext:
        """Move to `state`, recording the move. Raises if the table does not permit it."""
        if not is_legal_transition(self.state, state):
            raise IllegalTransitionError(self.state, state)
        record = TransitionRecord(
            source=self.state, target=state, stage=stage, attempt=self.attempt, detail=detail
        )
        return self.model_copy(update={"state": state, "history": (*self.history, record)})

    def begin_attempt(self, attempt: int, seed: int) -> ShotContext:
        """Start a fresh attempt, discarding the artefacts of the rejected one.

        History and bound assets survive: the transition log is the run's audit trail, and the
        assets were never the reason the take was rejected -- a retry reseeds a render, it does not
        rebind references.
        """
        return self.model_copy(
            update={
                "attempt": attempt,
                "seed": seed,
                "take": None,
                "render": None,
                "evaluation": None,
            }
        )

    def with_artifacts(
        self,
        *,
        asset_digests: dict[str, str] | None = None,
        assets: tuple[ResolvedAsset, ...] | None = None,
        take: Take | None = None,
        render: RenderResult | None = None,
        evaluation: EvaluationReport | None = None,
    ) -> ShotContext:
        """Attach stage output, leaving everything else untouched."""
        update: dict[str, object] = {}
        if asset_digests is not None:
            update["asset_digests"] = asset_digests
        if assets is not None:
            update["assets"] = assets
        if take is not None:
            update["take"] = take
        if render is not None:
            update["render"] = render
        if evaluation is not None:
            update["evaluation"] = evaluation
        return self.model_copy(update=update)
