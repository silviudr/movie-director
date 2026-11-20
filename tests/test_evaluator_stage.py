"""The evaluator: scoring, the retry signal, and persistence."""

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from movie_director.adapters import HttpRetrySettings, VllmClient
from movie_director.adapters.ffmpeg import FfmpegKeyframeExtractor
from movie_director.config import VllmRoleSettings
from movie_director.pipeline import ShotContext
from movie_director.schemas import (
    AssetKind,
    EvaluationCriterion,
    EvaluationReport,
    RenderResult,
    ResolvedAsset,
    Shot,
    Take,
)
from movie_director.stages import EvaluatorError, EvaluatorStage
from movie_director.stages.prompts import EVALUATOR_SYSTEM_PROMPT
from movie_director.storage import RunLayout
from tests.fixtures import load_fixture

FIXTURES = Path(__file__).parent / "fixtures"
Handler = Callable[[httpx.Request], httpx.Response]
NO_WAIT = HttpRetrySettings(max_attempts=1, initial_backoff_seconds=0.0, max_backoff_seconds=0.0)
PROMPT = "Close on Marlowe in the doorway, rain on his shoulders"


def _replaying(*fixtures: str) -> tuple[Handler, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        name = fixtures[min(len(seen) - 1, len(fixtures) - 1)]
        return httpx.Response(200, json=load_fixture(f"vllm/{name}.json"))

    return handler, seen


def _context(tmp_path: Path, layout: RunLayout) -> ShotContext:
    shot = Shot(id="scene-001-shot-000", index=0, visual_prompt=PROMPT, characters=("Marlowe",))
    reference = tmp_path / "marlowe.png"
    reference.write_bytes(b"\x89PNG reference")
    clip = layout.clip_path(shot.id, 42)
    clip.parent.mkdir(parents=True, exist_ok=True)
    clip.write_bytes(b"fake clip")
    take = Take(
        shot_id=shot.id,
        attempt=1,
        seed=42,
        model_id="fake-video-model",
        resolved_visual_prompt=PROMPT,
    )
    return ShotContext(shot=shot, seed=42).with_artifacts(
        assets=(
            ResolvedAsset(
                character="Marlowe",
                kind=AssetKind.REFERENCE_IMAGE,
                path=reference,
                digest="sha256:a",
            ),
        ),
        take=take,
        render=RenderResult(take=take, video_path=clip, duration_seconds=12.0, has_audio=False),
    )


def _stage(handler: Handler, layout: RunLayout, **kwargs: object) -> EvaluatorStage:
    client = VllmClient(
        "evaluator",
        VllmRoleSettings(model_id="vl"),
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        retry=NO_WAIT,
    )
    extractor = FfmpegKeyframeExtractor(
        ffmpeg=FIXTURES / "fake_ffmpeg.py", ffprobe=FIXTURES / "fake_ffprobe.py", count=3
    )
    return EvaluatorStage(client, extractor, layout, **kwargs)  # type: ignore[arg-type]


def _layout(tmp_path: Path) -> RunLayout:
    return RunLayout(output_root=tmp_path / "out", run_id="run-1")


@pytest.mark.asyncio
async def test_a_clean_take_passes_and_needs_no_retry(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    handler, _ = _replaying("eval_pass")
    ctx = await _stage(handler, layout).run(_context(tmp_path, layout))

    assert ctx.evaluation is not None
    assert ctx.evaluation.passed
    assert not ctx.needs_retry
    assert ctx.evaluation.failed_criteria == ()


@pytest.mark.asyncio
async def test_character_drift_sets_the_retry_signal(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    handler, _ = _replaying("eval_drift")
    ctx = await _stage(handler, layout).run(_context(tmp_path, layout))

    assert ctx.needs_retry
    assert ctx.evaluation is not None
    assert ctx.evaluation.failed_criteria == (EvaluationCriterion.CHARACTER_CONSISTENCY,)


@pytest.mark.asyncio
async def test_burned_in_text_sets_the_retry_signal(tmp_path: Path) -> None:
    """Principle 2 verified after rendering, not only enforced before it."""
    layout = _layout(tmp_path)
    handler, _ = _replaying("eval_burned_text")
    ctx = await _stage(handler, layout).run(_context(tmp_path, layout))

    assert ctx.needs_retry
    assert ctx.evaluation is not None
    assert ctx.evaluation.failed_criteria == (EvaluationCriterion.BURNED_IN_TEXT,)


@pytest.mark.asyncio
async def test_keyframes_are_extracted_into_the_take_directory(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    handler, _ = _replaying("eval_pass")
    await _stage(handler, layout).run(_context(tmp_path, layout))

    frames = sorted((layout.keyframes_dir("scene-001-shot-000", 42)).iterdir())
    assert [f.name for f in frames] == ["frame-00.png", "frame-01.png", "frame-02.png"]


@pytest.mark.asyncio
async def test_references_and_keyframes_both_reach_the_model(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    handler, seen = _replaying("eval_pass")
    await _stage(handler, layout).run(_context(tmp_path, layout))

    body = json.loads(seen[0].content)
    parts = body["messages"][1]["content"]
    images = [p for p in parts if p["type"] == "image_url"]
    assert len(images) == 4, "one reference plus three keyframes"
    assert all(p["image_url"]["url"].startswith("data:image/") for p in images)


@pytest.mark.asyncio
async def test_the_system_prompt_states_the_scoring_direction(tmp_path: Path) -> None:
    """The most invertible thing in the phase, so it is asserted rather than assumed."""
    layout = _layout(tmp_path)
    handler, seen = _replaying("eval_pass")
    await _stage(handler, layout).run(_context(tmp_path, layout))

    system = json.loads(seen[0].content)["messages"][0]["content"]
    assert system == EVALUATOR_SYSTEM_PROMPT
    assert "HIGHER IS ALWAYS BETTER" in system
    assert "burned_in_text = 1.0 means NO text is present" in system


@pytest.mark.asyncio
async def test_a_report_missing_a_criterion_is_re_asked(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    handler, seen = _replaying("eval_missing_criterion", "eval_pass")
    ctx = await _stage(handler, layout, max_reask_attempts=1).run(_context(tmp_path, layout))

    assert len(seen) == 2
    assert ctx.evaluation is not None
    assert ctx.evaluation.passed
    corrective = json.loads(seen[1].content)["messages"][-1]["content"]
    assert "burned_in_text" in corrective


@pytest.mark.asyncio
async def test_re_ask_exhaustion_raises(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    handler, seen = _replaying("eval_missing_criterion")
    with pytest.raises(EvaluatorError, match="did not return a valid report"):
        await _stage(handler, layout, max_reask_attempts=1).run(_context(tmp_path, layout))
    assert len(seen) == 2


@pytest.mark.asyncio
async def test_the_evaluation_sidecar_is_written_beside_the_take(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    handler, _ = _replaying("eval_drift")
    ctx = await _stage(handler, layout).run(_context(tmp_path, layout))

    sidecar = layout.evaluation_path("scene-001-shot-000", 42)
    assert sidecar.parent == layout.take_dir("scene-001-shot-000", 42)
    assert EvaluationReport.model_validate_json(sidecar.read_text()) == ctx.evaluation


@pytest.mark.asyncio
async def test_the_configured_threshold_is_applied(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    handler, _ = _replaying("eval_drift")
    ctx = await _stage(handler, layout, threshold=0.2).run(_context(tmp_path, layout))
    assert ctx.evaluation is not None
    assert ctx.evaluation.passed, "0.31 clears a 0.2 threshold"


@pytest.mark.asyncio
async def test_a_context_with_no_render_is_a_clear_error(tmp_path: Path) -> None:
    from movie_director.stages.errors import StageError

    layout = _layout(tmp_path)
    handler, _ = _replaying("eval_pass")
    shot = Shot(id="s0", index=0, visual_prompt=PROMPT)
    with pytest.raises(StageError, match="no render to judge"):
        await _stage(handler, layout).run(ShotContext(shot=shot))


def test_the_user_prompt_names_who_must_appear_and_which_image_is_whose() -> None:
    """Phase 11 calibration: unnamed references let the model score an empty shot 1.0."""
    from movie_director.stages.prompts import evaluator_user_prompt

    text = evaluator_user_prompt(
        PROMPT,
        reference_groups=[("Marlowe", 2), ("Vivian", 1)],
        keyframe_count=3,
        characters=("Marlowe", "Vivian"),
    )
    assert "Images 1-2: reference for Marlowe." in text
    assert "Image 3: reference for Vivian." in text
    assert "Images 4-6: keyframes" in text
    assert "The shot must show: Marlowe, Vivian -- 2 named people, each once." in text


def test_the_rubric_uses_a_severity_scale_not_caps() -> None:
    """Phase 11: mandatory caps flattened every take to the cap value, good or bad alike."""
    assert "at most" not in EVALUATOR_SYSTEM_PROMPT
    assert "Use the whole scale" in EVALUATOR_SYSTEM_PROMPT
    assert "absent, or clearly a different person, is a failure" in EVALUATOR_SYSTEM_PROMPT
    assert "Never try to recognise or name a real person" in EVALUATOR_SYSTEM_PROMPT


def test_observations_come_before_scores_in_the_schema() -> None:
    """Structured output is generated in schema order: critique first, numbers second."""
    from movie_director.stages import EvaluationResponse

    properties = list(EvaluationResponse.model_json_schema()["properties"])
    assert properties.index("observations") < properties.index("scores")


@pytest.mark.asyncio
async def test_observations_are_kept_in_the_report_notes(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    handler, _ = _replaying("eval_drift")
    ctx = await _stage(handler, layout).run(_context(tmp_path, layout))
    assert ctx.evaluation is not None
    assert "jaw is noticeably narrower" in ctx.evaluation.notes


@pytest.mark.asyncio
async def test_several_judgements_are_combined_by_median(tmp_path: Path) -> None:
    """Pass, drift, pass: the median character score is the passing one."""
    layout = _layout(tmp_path)
    handler, seen = _replaying("eval_pass", "eval_drift", "eval_pass")
    ctx = await _stage(handler, layout, samples=3).run(_context(tmp_path, layout))

    assert len(seen) == 3
    assert ctx.evaluation is not None
    scores = {s.criterion: s.score for s in ctx.evaluation.scores}
    assert scores[EvaluationCriterion.CHARACTER_CONSISTENCY] == 0.95
    assert ctx.evaluation.passed
    assert "[judgement 2]" in ctx.evaluation.notes


def test_zero_samples_is_rejected(tmp_path: Path) -> None:
    handler, _ = _replaying("eval_pass")
    with pytest.raises(ValueError, match="samples"):
        _stage(handler, _layout(tmp_path), samples=0)


def test_the_evaluator_is_told_which_text_is_intended() -> None:
    from movie_director.stages.prompts import evaluator_user_prompt

    with_text = evaluator_user_prompt(
        PROMPT, reference_groups=[], keyframe_count=3, characters=(), on_screen_text="THE DISCOVERY"
    )
    assert 'MEANT to show this exact text: "THE DISCOVERY"' in with_text
    without = evaluator_user_prompt(PROMPT, reference_groups=[], keyframe_count=3, characters=())
    assert "meant to show no text at all" in without


def test_a_voice_over_speaker_is_not_demanded_on_screen() -> None:
    from movie_director.stages.prompts import evaluator_user_prompt

    text = evaluator_user_prompt(
        PROMPT, reference_groups=[], keyframe_count=3, characters=("Cael",), heard_only=("Cael",)
    )
    assert "The shot must show: no named characters" in text
    assert "Only heard, never seen (voice-over): Cael" in text


def test_scripted_changes_are_not_continuity_failures() -> None:
    assert "Changes the shot description asks for are never failures" in EVALUATOR_SYSTEM_PROMPT


def test_the_judge_is_told_to_count_people_and_reject_duplicates() -> None:
    """The v3 two-shot showed Jonathan twice and was kept."""
    from movie_director.stages.prompts import EVALUATOR_SYSTEM_PROMPT

    assert "DUPLICATE" in EVALUATOR_SYSTEM_PROMPT
    assert "Count the people" in EVALUATOR_SYSTEM_PROMPT


def test_a_silent_visible_narrator_is_still_required_on_screen() -> None:
    """Jonathan in the elevator, his inner monologue playing as voice-over: his face was sent, so
    the judge must not be told he is only heard."""
    from movie_director.schemas.assets import AssetKind, ResolvedAsset
    from movie_director.schemas.shot import DialogueLine, Shot
    from movie_director.stages.evaluator import _heard_only

    shot = Shot(
        id="s",
        index=0,
        visual_prompt="Jonathan studies his reflection in the elevator mirror",
        dialogue=(
            DialogueLine(character="JONATHAN", text="A man should know his face.", voice_over=True),
            DialogueLine(character="CAEL", text="He never did.", voice_over=True),
        ),
        characters=("JONATHAN", "CAEL"),
    )
    face = ResolvedAsset(
        character="JONATHAN", kind=AssetKind.REFERENCE_IMAGE, path=Path("j.jpg"), digest="sha256:a"
    )
    ctx = ShotContext(shot=shot).with_artifacts(assets=(face,))
    assert _heard_only(ctx) == ("CAEL",)


def test_the_judge_is_told_when_everyone_shown_only_listens() -> None:
    from movie_director.stages.prompts import evaluator_user_prompt

    text = evaluator_user_prompt(
        "Close-up on Deea, listening",
        reference_groups=[("DEEA", 1)],
        keyframe_count=3,
        characters=["DEEA", "CAEL"],
        heard_only=["CAEL"],
        only_voice_over=True,
    )
    assert "the people shown only listen" in text
