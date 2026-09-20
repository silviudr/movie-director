"""Stub stages. The whole state machine is proven against these -- no GPU, no network."""

from __future__ import annotations

import asyncio
from pathlib import Path

from movie_director.pipeline import ShotContext, StageState
from movie_director.schemas import (
    CriterionScore,
    EvaluationCriterion,
    EvaluationReport,
    RenderResult,
    Take,
)


class RecordingStage:
    """Succeeds, and remembers every context it was handed."""

    def __init__(
        self,
        name: str,
        state: StageState,
        *,
        exclusive: bool = False,
        retry_entry: bool = False,
        delay: float = 0.0,
    ) -> None:
        self.name = name
        self.state = state
        self.exclusive = exclusive
        self.retry_entry = retry_entry
        self.delay = delay
        self.seen: list[ShotContext] = []

    @property
    def calls(self) -> int:
        return len(self.seen)

    @property
    def seeds(self) -> list[int]:
        return [ctx.seed for ctx in self.seen]

    async def run(self, ctx: ShotContext) -> ShotContext:
        self.seen.append(ctx)
        if self.delay:
            await asyncio.sleep(self.delay)
        return ctx


class AssetBindingStage(RecordingStage):
    """Attaches asset digests, as the real Asset Manager will."""

    async def run(self, ctx: ShotContext) -> ShotContext:
        ctx = await super().run(ctx)
        return ctx.with_artifacts(asset_digests={"character:lead": "sha256:deadbeef"})


class GeneratingStage(RecordingStage):
    """Attaches a Take and a RenderResult built from the context's current seed."""

    async def run(self, ctx: ShotContext) -> ShotContext:
        ctx = await super().run(ctx)
        take = Take(
            shot_id=ctx.shot.id,
            attempt=ctx.attempt,
            seed=ctx.seed,
            model_id="stub-generator",
            resolved_visual_prompt=ctx.shot.visual_prompt,
            negative_prompt="no subtitles, no captions, no on-screen text",
            asset_digests=dict(ctx.asset_digests),
        )
        render = RenderResult(
            take=take,
            video_path=Path(f"{ctx.shot.id}-{ctx.attempt}.mp4"),
            duration_seconds=ctx.shot.duration_seconds,
            has_audio=True,
        )
        return ctx.with_artifacts(take=take, render=render)


class EvaluatingStage(RecordingStage):
    """Rejects the first `reject_attempts` attempts, then accepts."""

    def __init__(self, name: str, state: StageState, *, reject_attempts: int = 0) -> None:
        super().__init__(name, state)
        self.reject_attempts = reject_attempts

    async def run(self, ctx: ShotContext) -> ShotContext:
        ctx = await super().run(ctx)
        rejected = ctx.attempt <= self.reject_attempts
        report = EvaluationReport(
            shot_id=ctx.shot.id,
            attempt=ctx.attempt,
            scores=(
                CriterionScore(
                    criterion=EvaluationCriterion.BURNED_IN_TEXT,
                    score=0.1 if rejected else 1.0,
                ),
            ),
        )
        return ctx.with_artifacts(evaluation=report)


class ExplodingStage(RecordingStage):
    """Raises, to prove a fault is recorded rather than propagated."""

    def __init__(self, name: str, state: StageState, *, message: str = "stub failure") -> None:
        super().__init__(name, state)
        self.message = message

    async def run(self, ctx: ShotContext) -> ShotContext:
        await super().run(ctx)
        raise RuntimeError(self.message)


class OverlapProbe(RecordingStage):
    """Records the maximum number of shots inside this stage at once."""

    def __init__(
        self,
        name: str,
        state: StageState,
        *,
        exclusive: bool = False,
        retry_entry: bool = False,
        delay: float = 0.01,
    ) -> None:
        super().__init__(name, state, exclusive=exclusive, retry_entry=retry_entry, delay=delay)
        self.in_flight = 0
        self.peak = 0

    async def run(self, ctx: ShotContext) -> ShotContext:
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            return await super().run(ctx)
        finally:
            self.in_flight -= 1
