"""Asset manager, generator and evaluator together under the Phase 3 runner.

Everything here is real code: a real subprocess renders, real ffmpeg stand-ins extract frames, and
a real vLLM client scores through a fake transport. Only the models themselves are absent -- which
is what Principle 3 asks for before any GPU time is spent.
"""

import sys
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from movie_director.adapters import HttpRetrySettings, VllmClient
from movie_director.adapters.ffmpeg import FfmpegKeyframeExtractor
from movie_director.adapters.generator import SubprocessRenderer
from movie_director.config import GeneratorSettings, VllmRoleSettings
from movie_director.pipeline import Pipeline, RetryPolicy, StageState
from movie_director.schemas import DialogueLine, EvaluationReport, Shot, Take
from movie_director.stages import (
    AssetLibrary,
    AssetManagerStage,
    EvaluatorStage,
    GeneratorStage,
)
from movie_director.storage import RunLayout
from tests.fixtures import load_fixture

FIXTURES = Path(__file__).parent / "fixtures"
Handler = Callable[[httpx.Request], httpx.Response]
NO_WAIT = HttpRetrySettings(max_attempts=1, initial_backoff_seconds=0.0, max_backoff_seconds=0.0)
PROMPT = "Close on Marlowe in the doorway, rain on his shoulders, jaw tight as he speaks"


def _verdicts(*fixtures: str) -> tuple[Handler, list[httpx.Request]]:
    """Answer with each verdict in turn, repeating the last once exhausted."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        name = fixtures[min(len(seen) - 1, len(fixtures) - 1)]
        return httpx.Response(200, json=load_fixture(f"vllm/{name}.json"))

    return handler, seen


def _shot() -> Shot:
    return Shot(
        id="scene-001-shot-000",
        index=0,
        visual_prompt=PROMPT,
        dialogue=(DialogueLine(character="Marlowe", text="You never called me back."),),
        characters=("Marlowe",),
    )


def _pipeline(
    asset_tree: Path, tmp_path: Path, handler: Handler, *, max_attempts: int = 3
) -> tuple[Pipeline, RunLayout]:
    layout = RunLayout(output_root=tmp_path / "out", run_id="run-1")
    generator_settings = GeneratorSettings(
        script_path=FIXTURES / "fake_inference.py",
        python_executable=Path(sys.executable),
        model_id="fake-video-model",
        timeout_seconds=30.0,
    )
    client = VllmClient(
        "evaluator",
        VllmRoleSettings(model_id="vl"),
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        retry=NO_WAIT,
    )
    pipeline = Pipeline(
        (
            AssetManagerStage(AssetLibrary(asset_tree)),
            GeneratorStage(
                SubprocessRenderer(generator_settings, layout),
                layout,
                model_id="fake-video-model",
            ),
            EvaluatorStage(
                client,
                FfmpegKeyframeExtractor(
                    ffmpeg=FIXTURES / "fake_ffmpeg.py",
                    ffprobe=FIXTURES / "fake_ffprobe.py",
                    count=3,
                ),
                layout,
            ),
        ),
        retry_policy=RetryPolicy(max_attempts=max_attempts),
    )
    return pipeline, layout


def _take_seeds(layout: RunLayout, shot_id: str) -> list[str]:
    return sorted(p.name for p in (layout.shot_dir(shot_id) / "takes").iterdir())


@pytest.mark.asyncio
async def test_a_clean_take_is_accepted_on_the_first_attempt(
    asset_tree: Path, tmp_path: Path
) -> None:
    handler, seen = _verdicts("eval_pass")
    pipeline, layout = _pipeline(asset_tree, tmp_path, handler)

    ctx = await pipeline.run_shot(_shot(), base_seed=42)

    assert ctx.state is StageState.ACCEPTED
    assert ctx.attempt == 1
    assert len(seen) == 1
    assert [str(r.target) for r in ctx.history] == [
        "binding_assets",
        "generating",
        "evaluating",
        "accepted",
    ]
    assert layout.clip_path("scene-001-shot-000", 42).is_file()
    assert layout.sidecar_path("scene-001-shot-000", 42).is_file()
    assert layout.evaluation_path("scene-001-shot-000", 42).is_file()


@pytest.mark.asyncio
async def test_a_rejected_take_is_reseeded_and_both_survive_on_disk(
    asset_tree: Path, tmp_path: Path
) -> None:
    """Fail-then-pass, with every artefact of both attempts kept."""
    handler, seen = _verdicts("eval_burned_text", "eval_pass")
    pipeline, layout = _pipeline(asset_tree, tmp_path, handler)

    ctx = await pipeline.run_shot(_shot(), base_seed=42)

    assert ctx.state is StageState.ACCEPTED
    assert ctx.attempt == 2
    assert len(seen) == 2

    edges = [(str(r.source), str(r.target)) for r in ctx.history]
    assert ("evaluating", "generating") in edges, "the retry edge should have been taken"

    seeds = _take_seeds(layout, "scene-001-shot-000")
    assert len(seeds) == 2
    assert "42" in seeds
    for seed in seeds:
        take_dir = layout.shot_dir("scene-001-shot-000") / "takes" / seed
        assert (take_dir / "clip.mp4").is_file()
        assert (take_dir / "take.json").is_file()
        assert (take_dir / "evaluation.json").is_file()


@pytest.mark.asyncio
async def test_the_rejected_take_kept_its_failing_verdict(asset_tree: Path, tmp_path: Path) -> None:
    """The first take's evaluation records why it was thrown away."""
    handler, _ = _verdicts("eval_burned_text", "eval_pass")
    pipeline, layout = _pipeline(asset_tree, tmp_path, handler)
    await pipeline.run_shot(_shot(), base_seed=42)

    first = EvaluationReport.model_validate_json(
        layout.evaluation_path("scene-001-shot-000", 42).read_text()
    )
    assert not first.passed
    assert "subtitles" in first.notes


@pytest.mark.asyncio
async def test_persistent_rejection_fails_after_exactly_max_attempts(
    asset_tree: Path, tmp_path: Path
) -> None:
    handler, seen = _verdicts("eval_drift")
    pipeline, layout = _pipeline(asset_tree, tmp_path, handler, max_attempts=3)

    ctx = await pipeline.run_shot(_shot(), base_seed=42)

    assert ctx.state is StageState.FAILED
    assert ctx.attempt == 3
    assert len(seen) == 3
    assert len(_take_seeds(layout, "scene-001-shot-000")) == 3
    assert "rejected on all 3" in ctx.history[-1].detail


@pytest.mark.asyncio
async def test_every_attempt_used_a_different_seed(asset_tree: Path, tmp_path: Path) -> None:
    handler, _ = _verdicts("eval_drift")
    pipeline, layout = _pipeline(asset_tree, tmp_path, handler, max_attempts=3)
    await pipeline.run_shot(_shot(), base_seed=42)

    seeds = _take_seeds(layout, "scene-001-shot-000")
    assert len(set(seeds)) == 3


@pytest.mark.asyncio
async def test_provenance_survives_to_the_sidecar(asset_tree: Path, tmp_path: Path) -> None:
    """Principle 4: a take on disk carries everything needed to reproduce it."""
    handler, _ = _verdicts("eval_pass")
    pipeline, layout = _pipeline(asset_tree, tmp_path, handler)
    await pipeline.run_shot(_shot(), base_seed=42)

    take = Take.model_validate_json(layout.sidecar_path("scene-001-shot-000", 42).read_text())
    assert take.seed == 42
    assert take.model_id == "fake-video-model"
    assert take.resolved_visual_prompt == PROMPT
    assert any(k.startswith("reference_image:marlowe") for k in take.asset_digests)
    assert any(k.startswith("voice_clip:marlowe") for k in take.asset_digests)
    assert "subtitles" in take.negative_prompt
