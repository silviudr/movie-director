"""The stage that asks for a clip.

The first `exclusive` stage: Phase 3's GPU lock finally has a real user. Two shots reaching a video
model at once would try to load tens of gigabytes of weights twice.
"""

from __future__ import annotations

import asyncio

from movie_director.adapters.generator import (
    DEFAULT_NEGATIVE_PROMPT,
    VideoRenderer,
    build_job,
)
from movie_director.pipeline.context import ShotContext
from movie_director.pipeline.state import StageState
from movie_director.schemas.take import RenderResult, Take
from movie_director.storage import RunLayout

__all__ = ["GeneratorStage"]


class GeneratorStage:
    """Renders one take of one shot, and records how to reproduce it."""

    name = "generator"
    state = StageState.GENERATING
    exclusive = True
    retry_entry = True

    def __init__(
        self,
        renderer: VideoRenderer,
        layout: RunLayout,
        *,
        model_id: str,
        negative_prompt: str = DEFAULT_NEGATIVE_PROMPT,
    ) -> None:
        self.renderer = renderer
        self.layout = layout
        self.model_id = model_id
        self.negative_prompt = negative_prompt

    async def run(self, ctx: ShotContext) -> ShotContext:
        """Render, then record.

        The seed is taken from the context -- Phase 3's retry policy derived it, and the generator
        never invents one.
        """
        output_path = self.layout.clip_path(ctx.shot.id, ctx.seed)
        job = build_job(
            ctx,
            model_id=self.model_id,
            output_path=output_path,
            negative_prompt=self.negative_prompt,
        )
        clip_path = await self.renderer.render(job)

        take = Take(
            shot_id=ctx.shot.id,
            attempt=ctx.attempt,
            seed=ctx.seed,
            model_id=self.model_id,
            resolved_visual_prompt=ctx.shot.visual_prompt,
            on_screen_text=ctx.shot.on_screen_text,
            negative_prompt=self.negative_prompt,
            asset_digests=dict(ctx.asset_digests),
        )
        await asyncio.to_thread(self.layout.write_sidecar, take)

        render = RenderResult(
            take=take,
            video_path=clip_path,
            duration_seconds=ctx.shot.duration_seconds,
            has_audio=bool(ctx.shot.dialogue or ctx.shot.sound),
        )
        return ctx.with_artifacts(take=take, render=render)
