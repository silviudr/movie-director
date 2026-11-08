"""The generator as a pipeline stage, including a retry through the Phase 3 runner."""

import sys
from pathlib import Path

import pytest

from movie_director.adapters.generator import SubprocessRenderer
from movie_director.config import GeneratorSettings
from movie_director.pipeline import Pipeline, RetryPolicy, ShotContext, StageState
from movie_director.schemas import DialogueLine, Shot, Take
from movie_director.stages import GeneratorStage
from movie_director.storage import RunLayout
from tests.stubs import EvaluatingStage, RecordingStage

FAKE_SCRIPT = Path(__file__).parent / "fixtures" / "fake_inference.py"
PROMPT = "Close on Marlowe in the doorway, rain on his shoulders"


def _shot(shot_id: str = "scene-001-shot-000") -> Shot:
    return Shot(
        id=shot_id,
        index=0,
        visual_prompt=PROMPT,
        dialogue=(DialogueLine(character="Marlowe", text="You never called me back."),),
        characters=("Marlowe",),
    )


def _stage(tmp_path: Path) -> tuple[GeneratorStage, RunLayout]:
    layout = RunLayout(output_root=tmp_path / "out", run_id="run-1")
    settings = GeneratorSettings(
        script_path=FAKE_SCRIPT,
        python_executable=Path(sys.executable),
        model_id="fake-video-model",
        timeout_seconds=30.0,
    )
    stage = GeneratorStage(
        SubprocessRenderer(settings, layout), layout, model_id="fake-video-model"
    )
    return stage, layout


@pytest.mark.asyncio
async def test_the_stage_produces_a_take_and_a_render_result(tmp_path: Path) -> None:
    stage, _ = _stage(tmp_path)
    ctx = await stage.run(ShotContext(shot=_shot(), seed=42))

    assert ctx.take is not None
    assert ctx.render is not None
    assert ctx.take.seed == 42
    assert ctx.take.model_id == "fake-video-model"
    assert ctx.render.video_path.is_file()
    assert ctx.render.has_audio is True


@pytest.mark.asyncio
async def test_the_take_records_the_caption_safe_prompt_and_the_negative_cues(
    tmp_path: Path,
) -> None:
    stage, _ = _stage(tmp_path)
    ctx = await stage.run(ShotContext(shot=_shot(), seed=42))
    assert ctx.take is not None
    assert ctx.take.resolved_visual_prompt == PROMPT
    assert "subtitles" in ctx.take.negative_prompt


@pytest.mark.asyncio
async def test_asset_digests_reach_the_take(tmp_path: Path) -> None:
    stage, _ = _stage(tmp_path)
    base = ShotContext(shot=_shot(), seed=42).with_artifacts(
        asset_digests={"reference_image:marlowe:a.png": "sha256:abc"}
    )
    ctx = await stage.run(base)
    assert ctx.take is not None
    assert ctx.take.asset_digests == {"reference_image:marlowe:a.png": "sha256:abc"}


@pytest.mark.asyncio
async def test_the_sidecar_is_written_and_parses_back(tmp_path: Path) -> None:
    stage, layout = _stage(tmp_path)
    ctx = await stage.run(ShotContext(shot=_shot(), seed=42))
    assert ctx.take is not None
    sidecar = layout.sidecar_path("scene-001-shot-000", 42)
    assert Take.model_validate_json(sidecar.read_text()) == ctx.take


@pytest.mark.asyncio
async def test_a_different_seed_renders_to_a_different_take_directory(tmp_path: Path) -> None:
    stage, layout = _stage(tmp_path)
    first = await stage.run(ShotContext(shot=_shot(), seed=1))
    second = await stage.run(ShotContext(shot=_shot(), attempt=2, seed=2))

    assert first.render is not None
    assert second.render is not None
    assert first.render.video_path != second.render.video_path
    assert layout.clip_path("scene-001-shot-000", 1).is_file()
    assert layout.clip_path("scene-001-shot-000", 2).is_file()


@pytest.mark.asyncio
async def test_through_the_runner_a_rejected_take_retries_and_both_survive(
    tmp_path: Path,
) -> None:
    """The Phase 3 retry path, now writing real files."""
    stage, layout = _stage(tmp_path)
    pipeline = Pipeline(
        (
            RecordingStage("assets", StageState.BINDING_ASSETS),
            stage,
            EvaluatingStage("evaluator", StageState.EVALUATING, reject_attempts=1),
        ),
        retry_policy=RetryPolicy(max_attempts=3),
    )

    ctx = await pipeline.run_shot(_shot(), base_seed=42)

    assert ctx.state is StageState.ACCEPTED
    assert ctx.attempt == 2
    takes_dir = layout.shot_dir("scene-001-shot-000") / "takes"
    seeds = sorted(p.name for p in takes_dir.iterdir())
    assert len(seeds) == 2, f"both attempts should have left a take directory, found {seeds}"
    assert "42" in seeds, "the first attempt used the base seed"


def test_the_stage_is_exclusive_and_the_retry_entry() -> None:
    assert GeneratorStage.exclusive is True
    assert GeneratorStage.retry_entry is True
    assert GeneratorStage.state is StageState.GENERATING


@pytest.mark.asyncio
async def test_a_title_card_with_intended_text_renders(tmp_path: Path) -> None:
    """The Three Deaths run: both title cards failed when the Take re-checked the prompt strictly.

    End to end through the real generator stage, which is the path no earlier test covered.
    """
    stage, _layout = _stage(tmp_path)
    shot = Shot(
        id="title-card",
        index=0,
        visual_prompt="Static title card, black paper with silver letterpress lettering",
        on_screen_text="THREE DEATHS, ONE JONATHAN, AND ONE PIE",
    )
    ctx = await stage.run(ShotContext(shot=shot, seed=1))
    assert ctx.take is not None
    assert ctx.take.on_screen_text == "THREE DEATHS, ONE JONATHAN, AND ONE PIE"
    assert ctx.render is not None
    assert ctx.render.video_path.is_file()
