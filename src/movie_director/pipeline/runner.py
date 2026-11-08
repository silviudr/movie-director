"""The runner: stages in sequence per shot, shots concurrently, retries in between.

The shape of this file is the point of Phase 3. Every transition it can make is assertable with
stub stages and no hardware, which is what Principle 3 asks for.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence

from pydantic import BaseModel, ConfigDict

from movie_director.pipeline.context import ShotContext
from movie_director.pipeline.errors import (
    PipelineError,
    RetryExhaustedError,
    StageExecutionError,
)
from movie_director.pipeline.retry import RetryPolicy
from movie_director.pipeline.stage import Stage
from movie_director.pipeline.state import StageState, is_legal_transition
from movie_director.schemas import EvaluationCriterion, Shot

__all__ = ["Pipeline", "RunReport"]


class RunReport(BaseModel):
    """What a finished run produced.

    A terminally failed shot does not stop the run, so both lists can be non-empty.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    accepted: tuple[ShotContext, ...] = ()
    failed: tuple[ShotContext, ...] = ()

    @property
    def total(self) -> int:
        return len(self.accepted) + len(self.failed)

    @property
    def all_accepted(self) -> bool:
        return not self.failed


class Pipeline:
    """Drives shots through an ordered sequence of stages."""

    def __init__(
        self,
        stages: Sequence[Stage],
        *,
        retry_policy: RetryPolicy | None = None,
        max_concurrent_shots: int = 2,
    ) -> None:
        self._validate(stages, max_concurrent_shots)
        self.stages = tuple(stages)
        self.retry_policy = retry_policy or RetryPolicy()
        self.max_concurrent_shots = max_concurrent_shots
        self._retry_index = next(i for i, s in enumerate(self.stages) if s.retry_entry)
        self._slots = asyncio.Semaphore(max_concurrent_shots)
        # Sole use of the machine for stages that load the video model. One GPU.
        self._exclusive = asyncio.Lock()

    @staticmethod
    def _validate(stages: Sequence[Stage], max_concurrent_shots: int) -> None:
        if not stages:
            msg = "a pipeline needs at least one stage"
            raise PipelineError(msg)
        if max_concurrent_shots < 1:
            msg = f"max_concurrent_shots must be >= 1, got {max_concurrent_shots}"
            raise PipelineError(msg)

        entries = [s.name for s in stages if s.retry_entry]
        if len(entries) != 1:
            msg = (
                f"exactly one stage must set retry_entry, found {len(entries)}: {entries}. "
                f"Without it the runner has nowhere to resume a rejected shot."
            )
            raise PipelineError(msg)

        state = StageState.PENDING
        for stage in stages:
            if not is_legal_transition(state, stage.state):
                msg = (
                    f"stage {stage.name!r} occupies {stage.state}, which is not reachable from "
                    f"{state}. Stage order must follow the transition table."
                )
                raise PipelineError(msg)
            state = stage.state

    async def run_shot(self, shot: Shot, *, base_seed: int = 0) -> ShotContext:
        """Run one shot to a terminal state. Never raises: faults land in the context."""
        ctx = ShotContext(shot=shot, seed=self.retry_policy.seed_for(base_seed, 1))
        index = 0
        detail = ""
        best: ShotContext | None = None

        while index < len(self.stages):
            stage = self.stages[index]
            # Jumping the index back to the retry stage is all a retry needs: this transition then
            # makes the EVALUATING -> GENERATING edge on its own.
            ctx = ctx.transition_to(stage.state, stage=stage.name, detail=detail)
            detail = ""

            try:
                ctx = await self._run_stage(stage, ctx)
            # Deliberately total: a stage fault is recorded on the context, never propagated,
            # so one bad shot cannot take down the run.
            except Exception as exc:
                error = StageExecutionError(stage.name, shot.id, ctx.attempt, exc)
                return ctx.transition_to(StageState.FAILED, stage=stage.name, detail=str(error))

            if ctx.needs_retry:
                # Only takes that passed the hard criteria on their own are candidates at all.
                if _passes_hard(ctx, self.retry_policy.hard_criteria):
                    best = _better_take(best, ctx)
                if not self.retry_policy.should_retry(ctx.attempt):
                    floor = self.retry_policy.accept_best_floor
                    if floor is not None and best is not None and _lowest(best) >= floor:
                        chosen = ctx.model_copy(
                            update={
                                "attempt": best.attempt,
                                "seed": best.seed,
                                "take": best.take,
                                "render": best.render,
                                "evaluation": best.evaluation,
                            }
                        )
                        return chosen.transition_to(
                            StageState.ACCEPTED,
                            stage=stage.name,
                            detail=(
                                f"accepted best of {ctx.attempt}: attempt {best.attempt}, "
                                f"lowest score {_lowest(best):.2f} (floor {floor:.2f})"
                            ),
                        )
                    exhausted = RetryExhaustedError(shot.id, ctx.attempt)
                    return ctx.transition_to(
                        StageState.FAILED, stage=stage.name, detail=str(exhausted)
                    )
                next_attempt = ctx.attempt + 1
                # Clearing the evaluation is what stops this being an infinite loop.
                ctx = ctx.begin_attempt(
                    next_attempt, self.retry_policy.seed_for(base_seed, next_attempt)
                )
                detail = f"rejected on attempt {ctx.attempt - 1}; retrying as {next_attempt}"
                index = self._retry_index
                continue

            index += 1

        return ctx.transition_to(StageState.ACCEPTED, stage=self.stages[-1].name)

    async def _run_stage(self, stage: Stage, ctx: ShotContext) -> ShotContext:
        if stage.exclusive:
            async with self._exclusive:
                return await stage.run(ctx)
        return await stage.run(ctx)

    async def run(
        self,
        shots: Sequence[Shot],
        *,
        base_seed: int = 0,
        on_settled: Callable[[ShotContext], None] | None = None,
    ) -> RunReport:
        """Run every shot, bounded by `max_concurrent_shots`.

        `on_settled` sees each shot the moment it reaches a terminal state, so a caller can record
        a decision durably without waiting for the whole run -- which may never finish.
        """
        results: list[ShotContext] = []

        async def _one(shot: Shot) -> None:
            async with self._slots:
                settled = await self.run_shot(shot, base_seed=base_seed)
                results.append(settled)
                if on_settled is not None:
                    on_settled(settled)

        async with asyncio.TaskGroup() as group:
            for shot in shots:
                group.create_task(_one(shot))

        order = {shot.id: i for i, shot in enumerate(shots)}
        results.sort(key=lambda c: order[c.shot.id])
        return RunReport(
            accepted=tuple(c for c in results if c.state is StageState.ACCEPTED),
            failed=tuple(c for c in results if c.state is StageState.FAILED),
        )


def _lowest(ctx: ShotContext) -> float:
    """A take is only as good as its worst criterion."""
    if ctx.evaluation is None or not ctx.evaluation.scores:
        return 0.0
    return min(score.score for score in ctx.evaluation.scores)


def _better_take(best: ShotContext | None, candidate: ShotContext) -> ShotContext:
    """Rank rejected takes by their worst score, then their mean; earlier attempts win ties."""
    if best is None:
        return candidate

    def rank(ctx: ShotContext) -> tuple[float, float]:
        scores = [s.score for s in ctx.evaluation.scores] if ctx.evaluation else [0.0]
        return (_lowest(ctx), sum(scores) / len(scores))

    return candidate if rank(candidate) > rank(best) else best


def _passes_hard(ctx: ShotContext, hard: frozenset[EvaluationCriterion]) -> bool:
    """Whether the take passed every hard criterion on its own merits."""
    if ctx.evaluation is None:
        return False
    return all(
        score.score >= ctx.evaluation.threshold
        for score in ctx.evaluation.scores
        if score.criterion in hard
    )
