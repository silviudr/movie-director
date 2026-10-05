"""Asking an out-of-process video model for a clip.

The job travels as a JSON file and the argument vector is fixed: prompts contain quotes, newlines
and apostrophes, and argv escaping is a class of bug worth designing out rather than debugging.
The file is also provenance -- when a render looks wrong you can read exactly what was asked for.

Crucially the job keeps `visual_prompt`, `dialogue` and `sound` as separate fields. The inference
script does the final model-specific formatting, so Principle 2's separation survives all the way
to the GPU boundary. Merging those fields is the operation the whole invariant exists to control;
the later it happens, the smaller the surface where it can go wrong.
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from typing import Annotated, Final, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from movie_director.adapters.errors import (
    GeneratorExitError,
    GeneratorOutputError,
    GeneratorTimeoutError,
)
from movie_director.config.settings import GeneratorSettings
from movie_director.pipeline.context import ShotContext
from movie_director.schemas.assets import AssetKind
from movie_director.storage import RunLayout

__all__ = [
    "DEFAULT_NEGATIVE_PROMPT",
    "GeneratorJob",
    "JobDialogueLine",
    "JobSoundCue",
    "SubprocessRenderer",
    "VideoRenderer",
    "build_job",
]

DEFAULT_NEGATIVE_PROMPT: Final[str] = (
    "subtitles, captions, closed captions, on-screen text, title cards, lower thirds, "
    "watermark, burned-in text, letterbox text, credits"
)
"""What must not appear in the frame.

Lives here rather than in the visual prompt: naming these terms is exactly what the caption-safety
rules forbid in a prompt, which is why Phase 2 made `Take.negative_prompt` a separate, deliberately
unchecked field.
"""


class JobDialogueLine(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    character: Annotated[str, Field(min_length=1)]
    text: Annotated[str, Field(min_length=1)]
    voice_clip: Path | None = None
    voice_over: bool = False


class JobSoundCue(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    description: Annotated[str, Field(min_length=1)]


class GeneratorJob(BaseModel):
    """Everything the inference script needs, and nothing it does not."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shot_id: Annotated[str, Field(min_length=1)]
    attempt: Annotated[int, Field(ge=1)]
    seed: Annotated[int, Field(ge=0)]
    model_id: Annotated[str, Field(min_length=1)]
    duration_seconds: Annotated[float, Field(gt=0)]

    visual_prompt: Annotated[str, Field(min_length=1)]
    """Only what the camera sees. Never contains spoken words -- see the module docstring."""

    dialogue: tuple[JobDialogueLine, ...] = ()
    sound: tuple[JobSoundCue, ...] = ()
    music: str = ""
    style: str = ""
    on_screen_text: str = ""
    negative_prompt: str = DEFAULT_NEGATIVE_PROMPT
    reference_images: tuple[Path, ...] = ()
    output_path: Path


def build_job(
    ctx: ShotContext, *, model_id: str, output_path: Path, negative_prompt: str | None = None
) -> GeneratorJob:
    """Assemble a job from a bound shot context.

    Each speaker is matched to their voice clip, and every resolved reference image is carried so
    the model has as much identity signal as the user supplied.
    """
    voices = {
        asset.character: asset.path for asset in ctx.assets if asset.kind is AssetKind.VOICE_CLIP
    }
    # Characters first, then the setting: the model caps references, and identity matters most.
    images = tuple(a.path for a in ctx.assets if a.kind is AssetKind.REFERENCE_IMAGE) + tuple(
        a.path for a in ctx.assets if a.kind is AssetKind.SCENE_REFERENCE
    )
    return GeneratorJob(
        shot_id=ctx.shot.id,
        attempt=ctx.attempt,
        seed=ctx.seed,
        model_id=model_id,
        duration_seconds=ctx.shot.duration_seconds,
        visual_prompt=ctx.shot.visual_prompt,
        dialogue=tuple(
            JobDialogueLine(
                character=line.character,
                text=line.text,
                voice_clip=voices.get(line.character),
                voice_over=line.voice_over,
            )
            for line in ctx.shot.dialogue
        ),
        sound=tuple(JobSoundCue(description=cue.description) for cue in ctx.shot.sound),
        music=ctx.shot.music,
        style=ctx.shot.style,
        on_screen_text=ctx.shot.on_screen_text,
        negative_prompt=negative_prompt if negative_prompt is not None else DEFAULT_NEGATIVE_PROMPT,
        reference_images=images,
        output_path=output_path,
    )


@runtime_checkable
class VideoRenderer(Protocol):
    """Given a job, produce a clip.

    A narrow substitution seam, not the pluggability abstraction
    `backlog/2026-09-20-generator-pluggability.md` asks about -- that question is about pipeline
    *shape* (only H3 produces synchronised dialogue natively; the alternatives would force an extra
    audio stage), and an interface does not answer it.
    """

    async def render(self, job: GeneratorJob) -> Path:
        """Return the path of the clip produced, or raise a `GeneratorError`."""
        ...


class SubprocessRenderer:
    """Runs the user's inference script out of process.

    Diffusion models have a different execution graph and memory model from the autoregressive
    models vLLM serves, which is why this is a subprocess rather than another HTTP client.
    """

    def __init__(self, settings: GeneratorSettings, layout: RunLayout) -> None:
        self.settings = settings
        self.layout = layout

    async def render(self, job: GeneratorJob) -> Path:
        take_dir = await asyncio.to_thread(self.layout.ensure_take_dir, job.shot_id, job.seed)
        job_path = take_dir / self.layout.job_path(job.shot_id, job.seed).name
        await asyncio.to_thread(job_path.write_text, job.model_dump_json(indent=2))

        # Fixed argv, no shell: the prompt reaches the process through the file, never the command
        # line, so there is nothing to escape and nothing to interpolate.
        process = await asyncio.create_subprocess_exec(
            str(self.settings.python_executable),
            str(self.settings.script_path),
            str(job_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            _stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=self.settings.timeout_seconds
            )
        except TimeoutError:
            process.kill()
            with contextlib.suppress(ProcessLookupError):
                await process.wait()
            raise GeneratorTimeoutError(job.shot_id, self.settings.timeout_seconds) from None

        if process.returncode:
            raise GeneratorExitError(
                job.shot_id, process.returncode, stderr.decode(errors="replace")
            )

        if not await asyncio.to_thread(job.output_path.is_file):
            raise GeneratorOutputError(job.shot_id, str(job.output_path))

        return job.output_path
