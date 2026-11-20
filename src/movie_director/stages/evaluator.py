"""Judging a rendered take, and closing the retry loop.

This is where Principle 2 is checked *after* rendering. The Director keeps dialogue out of the
prompt and the schema enforces it, but a video model can still hallucinate lettering into a frame
on its own. `burned_in_text` is therefore a first-class criterion, and a take that failed it gets
reseeded rather than kept.

Rejection stays data: this stage attaches a failing report and stops. Phase 3's runner reads
`needs_retry` and decides what to do, exactly as it does for every other rejection.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from movie_director.adapters.ffmpeg import KeyframeExtractor
from movie_director.adapters.messages import Message, image_from_bytes
from movie_director.adapters.protocols import ChatClient
from movie_director.pipeline.context import ShotContext
from movie_director.pipeline.state import StageState
from movie_director.schemas.assets import AssetKind
from movie_director.schemas.evaluation import (
    CriterionScore,
    EvaluationCriterion,
    EvaluationReport,
)
from movie_director.stages.errors import StageError
from movie_director.stages.prompts import (
    EVALUATOR_SYSTEM_PROMPT,
    evaluator_reask_prompt,
    evaluator_user_prompt,
)
from movie_director.stages.reask import ask_with_reask
from movie_director.storage import RunLayout

__all__ = ["EvaluationResponse", "EvaluatorError", "EvaluatorStage", "ScoreEntry"]


class EvaluatorError(StageError):
    """The vision model never returned a complete, valid report."""

    def __init__(self, attempts: int, last_feedback: str) -> None:
        self.attempts = attempts
        self.last_feedback = last_feedback
        super().__init__(
            f"the evaluator did not return a valid report after {attempts} attempt(s). "
            f"Last problem: {last_feedback}"
        )


class ScoreEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion: EvaluationCriterion
    score: Annotated[float, Field(ge=0.0, le=1.0)]
    comment: str = ""


class EvaluationResponse(BaseModel):
    """The verdict as the model returns it.

    Every criterion is required. A partial report would otherwise be scored as if the missing
    criteria had passed, which is the wrong way for this to fail.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    observations: tuple[str, ...]
    """Written before the scores, and ordered first in the schema on purpose: structured output
    is generated in schema order, so the model must name what it sees before committing to
    numbers. Found in Phase 11 calibration -- without it the model scored a shot with nobody in
    it 1.0 for character consistency."""

    scores: tuple[ScoreEntry, ...]
    notes: str = ""

    @model_validator(mode="after")
    def _every_criterion_scored_exactly_once(self) -> Self:
        seen = [entry.criterion for entry in self.scores]
        missing = sorted(set(EvaluationCriterion) - set(seen))
        duplicates = sorted({c for c in seen if seen.count(c) > 1})
        if missing or duplicates:
            parts = []
            if missing:
                parts.append(f"missing scores for {[str(c) for c in missing]}")
            if duplicates:
                parts.append(f"duplicate scores for {[str(c) for c in duplicates]}")
            msg = "; ".join(parts) + ". Score each of the five criteria exactly once."
            raise ValueError(msg)
        return self


class EvaluatorStage:
    """Scores a rendered take against its references."""

    name = "evaluator"
    state = StageState.EVALUATING
    exclusive = False
    retry_entry = False

    def __init__(
        self,
        client: ChatClient,
        extractor: KeyframeExtractor,
        layout: RunLayout,
        *,
        threshold: float = 0.7,
        max_reask_attempts: int = 1,
        samples: int = 1,
        downscale: Callable[[Path, Path], Awaitable[Path]] | None = None,
    ) -> None:
        if samples < 1:
            msg = f"samples must be >= 1, got {samples}"
            raise ValueError(msg)
        self.client = client
        self.samples = samples
        self.downscale = downscale
        """Shrinks each image before it is sent. Without it, large references can overflow the
        vision model's context; the composition root wires an ffmpeg-based one."""
        self.extractor = extractor
        self.layout = layout
        self.threshold = threshold
        self.max_reask_attempts = max_reask_attempts

    async def run(self, ctx: ShotContext) -> ShotContext:
        if ctx.render is None:
            msg = f"shot {ctx.shot.id!r} reached the evaluator with no render to judge"
            raise StageError(msg)

        keyframes = await self.extractor.extract(
            ctx.render.video_path, into=self.layout.keyframes_dir(ctx.shot.id, ctx.seed)
        )

        # References first, then keyframes in time order -- the user prompt describes the images
        # in exactly that order so the model knows which is which.
        references = tuple(
            asset.path for asset in ctx.assets if asset.kind is AssetKind.REFERENCE_IMAGE
        )
        # Off the event loop: reference images can be several megabytes, and other shots are
        # meant to be progressing concurrently while this one waits on the vision model.
        sources = (*references, *keyframes)
        if self.downscale is not None:
            scaled_dir = self.layout.take_dir(ctx.shot.id, ctx.seed) / "evaluated"
            sources = tuple(
                [
                    await self.downscale(path, scaled_dir / f"{index:02d}-{path.stem}.jpg")
                    for index, path in enumerate(sources)
                ]
            )
        raw = await asyncio.gather(*(asyncio.to_thread(path.read_bytes) for path in sources))
        images = tuple(
            image_from_bytes(data, _media_type(path))
            for path, data in zip(sources, raw, strict=True)
        )

        messages = [
            Message(role="system", content=EVALUATOR_SYSTEM_PROMPT),
            Message(
                role="user",
                content=evaluator_user_prompt(
                    ctx.shot.visual_prompt,
                    reference_groups=_group_by_character(ctx),
                    keyframe_count=len(keyframes),
                    characters=ctx.shot.characters,
                    on_screen_text=ctx.shot.on_screen_text,
                    heard_only=_heard_only(ctx),
                    only_voice_over=bool(ctx.shot.dialogue)
                    and all(line.voice_over for line in ctx.shot.dialogue),
                ),
                images=images,
            ),
        ]

        # Several independent judgements, median per criterion. Found in Phase 11: the same take
        # scored 0.8, 0.2 and 1.0 on three runs, so a single reply is a coin toss; a median of three
        # separated good takes from bad ones on the calibration set.
        responses = [
            await ask_with_reask(
                self.client,
                messages,
                EvaluationResponse,
                max_reask_attempts=self.max_reask_attempts,
                build_reask=evaluator_reask_prompt,
                on_exhausted=EvaluatorError,
            )
            for _ in range(self.samples)
        ]
        report = _median_report(responses, ctx=ctx, threshold=self.threshold)
        await asyncio.to_thread(self.layout.write_evaluation, report, seed=ctx.seed)
        return ctx.with_artifacts(evaluation=report)


def _media_type(path: Path) -> str:
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(path.suffix.lower(), "image/png")


def _group_by_character(ctx: ShotContext) -> list[tuple[str, int]]:
    """(character, how many reference images) in the order the images are sent."""
    groups: list[tuple[str, int]] = []
    for asset in ctx.assets:
        if asset.kind is not AssetKind.REFERENCE_IMAGE:
            continue
        if groups and groups[-1][0] == asset.character:
            groups[-1] = (asset.character, groups[-1][1] + 1)
        else:
            groups.append((asset.character, 1))
    return groups


def _median_report(
    responses: list[EvaluationResponse], *, ctx: ShotContext, threshold: float
) -> EvaluationReport:
    """Combine independent judgements: the median score per criterion, every observation kept."""
    by_criterion: dict[EvaluationCriterion, list[ScoreEntry]] = {}
    for response in responses:
        for entry in response.scores:
            by_criterion.setdefault(entry.criterion, []).append(entry)
    scores = []
    for criterion, entries in by_criterion.items():
        ranked = sorted(entries, key=lambda e: e.score)
        middle = ranked[len(ranked) // 2]
        scores.append(
            CriterionScore(criterion=criterion, score=middle.score, comment=middle.comment)
        )
    notes: list[str] = []
    for index, response in enumerate(responses, start=1):
        prefix = f"[judgement {index}] " if len(responses) > 1 else ""
        notes.extend(f"{prefix}{line}" for line in (response.notes, *response.observations) if line)
    return EvaluationReport(
        shot_id=ctx.shot.id,
        attempt=ctx.attempt,
        scores=tuple(scores),
        threshold=threshold,
        notes="\n".join(notes),
    )


def _heard_only(ctx: ShotContext) -> tuple[str, ...]:
    """Speakers whose every line is a voice-over and whose face was not sent: nobody should see
    them. Someone shown silently while their inner monologue plays -- Jonathan in the elevator --
    is still required on screen."""
    speakers = {line.character for line in ctx.shot.dialogue}
    on_screen = {line.character for line in ctx.shot.dialogue if not line.voice_over}
    on_screen.update(
        asset.character for asset in ctx.assets if asset.kind is AssetKind.REFERENCE_IMAGE
    )
    return tuple(sorted(speakers - on_screen))
