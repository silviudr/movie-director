"""The composition root: where `Settings` finally meets the stages.

The only module that reads configuration and builds components. Everything below it takes what it
needs as arguments, which is what has kept `pipeline/` free of `config/` for ten phases.
"""

from __future__ import annotations

import contextlib
import json
import re
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from movie_director.adapters.ffmpeg import FfmpegKeyframeExtractor, downscale_image
from movie_director.adapters.generator import SubprocessRenderer
from movie_director.adapters.protocols import ChatClient
from movie_director.adapters.vllm import VllmClient
from movie_director.config.settings import Settings
from movie_director.pipeline.context import ShotContext
from movie_director.pipeline.runner import Pipeline
from movie_director.pipeline.state import StageState
from movie_director.schemas.evaluation import EvaluationReport
from movie_director.schemas.scene import Scene
from movie_director.schemas.shot import Shot
from movie_director.stages.assets import AssetLibrary, AssetManagerStage
from movie_director.stages.director import Director
from movie_director.stages.evaluator import EvaluatorStage
from movie_director.stages.generator import GeneratorStage
from movie_director.stages.post import AcceptedClip, PostProduction
from movie_director.storage import KEPT_NAME, RunLayout, new_run_id

__all__ = [
    "RunSummary",
    "build_pipeline",
    "faceless_on_screen",
    "find_accepted_take",
    "plan_script",
    "plan_warnings",
    "rekey_scene",
    "run_script",
    "summarise_run",
]


class RunSummary(BaseModel):
    """What a finished run produced."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: Annotated[str, Field(min_length=1)]
    scene_title: str
    reel_path: Path | None
    accepted: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    resumed: tuple[str, ...] = ()

    @property
    def total_shots(self) -> int:
        return len(self.accepted) + len(self.failed) + len(self.resumed)


def find_accepted_take(layout: RunLayout, shot_id: str) -> tuple[int, Path] | None:
    """Return the seed and clip of an already-accepted take, if one is on disk.

    This is all `--resume` needs. The Evaluator's `evaluation.json` from Phase 9 already records
    the verdict, so resume adds no bookkeeping of its own: the artefacts are the state, which is
    why this does not contradict ADR-001's rejection of durable execution.
    """
    takes_dir = layout.shot_dir(shot_id) / "takes"
    if not takes_dir.is_dir():
        return None
    for take_dir in sorted(takes_dir.iterdir(), key=lambda p: p.name):
        verdict = take_dir / "evaluation.json"
        clip = take_dir / "clip.mp4"
        if not verdict.is_file() or not clip.is_file():
            continue
        # A take kept as the best of N failed its own verdict. Without this marker, resume
        # re-rendered all seven such shots of the Three Deaths run.
        if (take_dir / KEPT_NAME).is_file():
            return int(take_dir.name), clip
        with contextlib.suppress(ValueError):
            if EvaluationReport.model_validate_json(verdict.read_text()).passed:
                return int(take_dir.name), clip
    return None


def build_pipeline(
    settings: Settings, layout: RunLayout, *, evaluator_client: ChatClient | None = None
) -> tuple[Pipeline, list[VllmClient]]:
    """Assemble the three per-shot stages. Returns any clients it created, for closing."""
    created: list[VllmClient] = []

    client: ChatClient | None = evaluator_client
    if client is None:
        owned = VllmClient("evaluator", settings.vllm.evaluator)
        created.append(owned)
        client = owned

    stages = (
        AssetManagerStage(
            AssetLibrary(settings.paths.asset_root),
            require_voice_clips=settings.pipeline.require_voice_clips,
        ),
        GeneratorStage(
            SubprocessRenderer(settings.generator, layout),
            layout,
            model_id=settings.generator.model_id,
        ),
        EvaluatorStage(
            client,
            FfmpegKeyframeExtractor(ffmpeg=settings.paths.ffmpeg, ffprobe=settings.paths.ffprobe),
            layout,
            threshold=settings.pipeline.evaluation_threshold,
            samples=settings.pipeline.evaluation_samples,
            downscale=partial(downscale_image, ffmpeg=settings.paths.ffmpeg),
        ),
    )
    pipeline = Pipeline(
        stages,
        retry_policy=settings.pipeline.retry_policy(),
        max_concurrent_shots=settings.pipeline.max_concurrent_shots,
    )
    return pipeline, created


async def run_script(
    settings: Settings,
    script_text: str,
    *,
    run_id: str | None = None,
    resume: bool = False,
    base_seed: int = 0,
    plan: Scene | None = None,
    director_client: ChatClient | None = None,
    evaluator_client: ChatClient | None = None,
) -> RunSummary:
    """Script text in, finished reel out.

    `plan` is a breakdown already approved with `movie-director plan --json`: the Director is not
    called, so the run films exactly the shots that were reviewed. Found on the first real script:
    a 22-shot breakdown that had passed twice failed all three Director attempts overnight, and
    the run died before rendering anything. A saved plan also keeps `--resume` honest, since
    re-directing could hand the same shot ids to different shots.
    """
    run_id = run_id or new_run_id()
    layout = RunLayout(output_root=settings.paths.output_root, run_id=run_id)
    created: list[VllmClient] = []

    try:
        if plan is not None:
            scene = rekey_scene(plan, run_id)
        else:
            dclient = director_client
            if dclient is None:
                owned = VllmClient("director", settings.vllm.director)
                created.append(owned)
                dclient = owned
            scene = await _director(settings, dclient).direct(script_text, scene_id=run_id)

        pipeline, more = build_pipeline(settings, layout, evaluator_client=evaluator_client)
        created.extend(more)

        clips, resumed, to_run = _partition(scene, layout, resume=resume)
        for shot in to_run:
            _forget_kept(layout, shot.id)
        report = (
            await pipeline.run(
                to_run, base_seed=base_seed, on_settled=partial(_mark_if_kept, layout)
            )
            if to_run
            else None
        )

        accepted: list[str] = []
        failed: list[str] = []
        decisions: dict[str, dict[str, object]] = {
            shot_id: {"outcome": "resumed", "detail": "accepted take found on disk"}
            for shot_id in resumed
        }
        if report is not None:
            for ctx in (*report.accepted, *report.failed):
                last = ctx.history[-1] if ctx.history else None
                detail = last.detail if last else ""
                outcome = (
                    "failed"
                    if ctx in report.failed
                    else "best_of_n"
                    if detail.startswith("accepted best of")
                    else "accepted"
                )
                decisions[ctx.shot.id] = {
                    "outcome": outcome,
                    "attempts": ctx.attempt,
                    "seed": ctx.seed,
                    "detail": detail,
                }
            for ctx in report.accepted:
                accepted.append(ctx.shot.id)
                if ctx.render is not None:
                    clips.append((ctx.shot.index, ctx.shot.id, ctx.render.video_path))
            failed = [ctx.shot.id for ctx in report.failed]

        reel: Path | None = None
        if clips:
            post = PostProduction(layout, ffmpeg=settings.paths.ffmpeg)
            reel = await post.assemble(clips)

        # Decisions made in memory -- notably a shot kept as the best of N rejected takes -- are
        # otherwise invisible afterwards. Found in Phase 11 calibration: `inspect` showed every
        # take of a rescued shot as rejected, with nothing saying it reached the reel anyway.
        layout.run_dir.mkdir(parents=True, exist_ok=True)
        (layout.run_dir / "run.json").write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "scene_title": scene.title,
                    "style": _scene_style(scene),
                    "shots": {k: decisions[k] for k in sorted(decisions)},
                },
                indent=2,
            )
        )

        return RunSummary(
            run_id=run_id,
            scene_title=scene.title,
            reel_path=reel,
            accepted=tuple(accepted),
            failed=tuple(failed),
            resumed=tuple(resumed),
        )
    finally:
        for client in created:
            await client.aclose()


def _mark_if_kept(layout: RunLayout, ctx: ShotContext) -> None:
    """Mark a take kept as the best of N the moment it is chosen, so a crash later in the run
    does not cost it on resume."""
    last = ctx.history[-1] if ctx.history else None
    if ctx.state is StageState.ACCEPTED and last and last.detail.startswith("accepted best of"):
        kept = layout.kept_path(ctx.shot.id, ctx.seed)
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps({"detail": last.detail}, indent=2))


def _forget_kept(layout: RunLayout, shot_id: str) -> None:
    """Drop old best-of-N markers for a shot about to be rendered again. A rerun overwrites the
    same seeds' clips and verdicts; a stale marker would make resume trust the new take."""
    takes = layout.shot_dir(shot_id) / "takes"
    if takes.is_dir():
        for marker in takes.glob(f"*/{KEPT_NAME}"):
            marker.unlink()


def _director(settings: Settings, client: ChatClient) -> Director:
    """The Director, told who has a face and, if configured, the film's fixed look."""
    return Director(
        client,
        target_duration_seconds=settings.pipeline.shot_duration_seconds,
        cast=AssetLibrary(settings.paths.asset_root).cast(),
        style=settings.pipeline.style,
    )


def faceless_on_screen(scene: Scene, library: AssetLibrary) -> list[str]:
    """Characters a plan puts on screen who have no reference image.

    Each would fail its shot at the asset stage, after the plan was approved. Found filming both
    episodes, where this check was done by hand: a voice-only character planned "seen from the
    back", and an analyst with no face yet.
    """
    problems = []
    for shot in scene.shots:
        heard_only = {d.character for d in shot.dialogue} - {
            d.character for d in shot.dialogue if not d.voice_over
        }
        for name in shot.characters:
            if name not in heard_only and not library.has_face(name):
                problems.append(f"shot {shot.index:02d}: {name} is on screen but has no face")
    return problems


# Words that make the video model garble a line spoken in the same shot. Found in Episode 2: a shot
# of Fiona "glitching, as if the video feed is corrupting" came out as babble instead of her line.
_SPEECH_GARBLERS = re.compile(
    r"\b(glitch\w*|distort\w*|corrupt\w*|stutter\w*|garbl\w*|warbl\w*)\b",
    re.IGNORECASE,
)


def plan_warnings(scene: Scene, library: AssetLibrary) -> list[str]:
    """Everything in a plan likely to spoil a shot, to be fixed before filming.

    Adds two checks, both found watching Episode 2, to `faceless_on_screen`:

    - an off-screen line by a character who HAS a face, over someone else on screen. The video
      model puts the line in the visible person's mouth - Tom's phone call came out in Jonathan's
      voice - so the speaker should be shown instead. (A speaker with no face has no alternative.)
    - a spoken shot described with glitch or distortion words, which garble the speech.
    """
    problems = faceless_on_screen(scene, library)
    for shot in scene.shots:
        heard_only = {d.character for d in shot.dialogue} - {
            d.character for d in shot.dialogue if not d.voice_over
        }
        seen = [name for name in shot.characters if name not in heard_only]
        for name in sorted(heard_only):
            if seen and library.has_face(name):
                problems.append(
                    f"shot {shot.index:02d}: {name} speaks off-screen over {', '.join(seen)}, who "
                    f"may get the voice - show {name} speaking instead"
                )
        if shot.dialogue:
            text = " ".join([shot.visual_prompt, *(s.description for s in shot.sound)])
            found = sorted({m.group(0).lower() for m in _SPEECH_GARBLERS.finditer(text)})
            if found:
                problems.append(
                    f'shot {shot.index:02d}: "{", ".join(found)}" in a shot with spoken lines '
                    f"may garble the speech - keep the effect out of the spoken shot"
                )
    return sorted(problems, key=lambda p: p.split(":")[0])


def rekey_scene(scene: Scene, run_id: str) -> Scene:
    """A saved plan, with its scene and shot ids renamed for this run.

    `plan` names everything `plan-shot-NNN`; takes are filed by shot id, so the ids must carry the
    run id exactly as a directed run's would.
    """
    shots = tuple(
        shot.model_copy(update={"id": f"{run_id}-shot-{shot.index:03d}"}) for shot in scene.shots
    )
    return scene.model_copy(update={"id": run_id, "shots": shots})


def _partition(
    scene: Scene, layout: RunLayout, *, resume: bool
) -> tuple[list[AcceptedClip], list[str], list[Shot]]:
    """Split shots into those already rendered and accepted, and those still to run."""
    clips: list[AcceptedClip] = []
    resumed: list[str] = []
    to_run: list[Shot] = []

    for shot in scene.shots:
        existing = find_accepted_take(layout, shot.id) if resume else None
        if existing is None:
            to_run.append(shot)
        else:
            _seed, clip = existing
            clips.append((shot.index, shot.id, clip))
            resumed.append(shot.id)
    return clips, resumed, to_run


def summarise_run(layout: RunLayout) -> Sequence[str]:
    """Human-readable lines describing what is on disk for a run.

    Also the honest current answer to the backlog indexing question: if reading this across many
    runs becomes painful, that is the evidence an index would need.
    """
    lines: list[str] = [f"run {layout.run_id}  ({layout.run_dir})"]
    shots_dir = layout.run_dir / "shots"
    if not shots_dir.is_dir():
        lines.append("  no shots recorded")
        return lines

    for shot_dir in sorted(shots_dir.iterdir()):
        lines.append(f"  shot {shot_dir.name}")
        takes = shot_dir / "takes"
        if not takes.is_dir():
            continue
        for take_dir in sorted(takes.iterdir(), key=lambda p: int(p.name)):
            verdict = take_dir / "evaluation.json"
            if not verdict.is_file():
                lines.append(f"    seed {take_dir.name}: no verdict recorded")
                continue
            report = EvaluationReport.model_validate_json(verdict.read_text())
            status = "accepted" if report.passed else "rejected"
            failures = ", ".join(str(c) for c in report.failed_criteria) or "-"
            lines.append(f"    seed {take_dir.name}: {status}  failed: {failures}")
    decisions_file = layout.run_dir / "run.json"
    if decisions_file.is_file():
        shots = json.loads(decisions_file.read_text()).get("shots", {})
        lines.append("  decisions:")
        lines.extend(
            f"    {shot_id}: {d['outcome']}  {d.get('detail', '')}".rstrip()
            for shot_id, d in shots.items()
        )
    if layout.reel_path.is_file():
        lines.append(f"  reel: {layout.reel_path}")
    return lines


def _scene_style(scene: Scene) -> str:
    return next((shot.style for shot in scene.shots if shot.style), "")


async def plan_script(
    settings: Settings,
    script_text: str,
    *,
    scene_id: str = "plan",
    director_client: ChatClient | None = None,
) -> Scene:
    """Run only the Director: see the shot breakdown before spending any GPU time on renders."""
    client = director_client
    owned: VllmClient | None = None
    if client is None:
        owned = VllmClient("director", settings.vllm.director)
        client = owned
    try:
        return await _director(settings, client).direct(script_text, scene_id=scene_id)
    finally:
        if owned is not None:
            await owned.aclose()
