"""The live evaluator scored against human verdicts on real takes. Opt-in; see calibration/."""

import json
from pathlib import Path

import pytest

from movie_director.adapters import VllmClient
from movie_director.config import Settings
from movie_director.pipeline import ShotContext
from movie_director.schemas import AssetKind, RenderResult, ResolvedAsset, Shot, Take
from movie_director.stages import EvaluatorStage
from movie_director.storage import RunLayout

pytestmark = pytest.mark.gpu

CALIBRATION = Path(__file__).parent / "calibration"
CASES = json.loads((CALIBRATION / "cases.json").read_text())


class StaticFrames:
    """Hands the evaluator the keyframes that were extracted from the real take."""

    def __init__(self, frames: tuple[Path, ...]) -> None:
        self.frames = frames

    async def extract(self, clip: Path, *, into: Path) -> tuple[Path, ...]:
        return self.frames


def _context(case: dict[str, object]) -> ShotContext:
    characters = tuple(str(c) for c in case["characters"])  # type: ignore[attr-defined]
    shot = Shot(
        id=str(case["case"]),
        index=0,
        visual_prompt=str(case["visual_prompt"]),
        characters=characters,
    )
    take = Take(
        shot_id=shot.id,
        attempt=1,
        seed=1,
        model_id="calibration",
        resolved_visual_prompt=shot.visual_prompt,
    )
    assets = tuple(
        ResolvedAsset(
            character=c,
            kind=AssetKind.REFERENCE_IMAGE,
            path=CALIBRATION / "marlowe-ref.jpg",
            digest="sha256:calibration",
        )
        for c in characters
    )
    return ShotContext(shot=shot).with_artifacts(
        assets=assets,
        take=take,
        render=RenderResult(
            take=take, video_path=Path("unused.mp4"), duration_seconds=6.0, has_audio=True
        ),
    )


REPEATS = 3
"""A single reply per case proved too noisy to compare prompts: one run passed a take with a lit
EXIT sign at burned_in_text=1.0 that three later runs all failed. The verdict is a majority."""


async def score_all(settings: Settings, tmp: Path) -> list[tuple[str, str, str, dict[str, float]]]:
    results = []
    async with VllmClient("evaluator", settings.vllm.evaluator) as client:
        for case in CASES:
            frames = tuple(sorted((CALIBRATION / case["case"]).glob("frame-*.jpg")))
            passes = 0
            lowest: dict[str, float] = {}
            for _ in range(REPEATS):
                stage = EvaluatorStage(
                    client,
                    StaticFrames(frames),
                    RunLayout(output_root=tmp, run_id="calibration"),
                    threshold=settings.pipeline.evaluation_threshold,
                )
                ctx = await stage.run(_context(case))
                assert ctx.evaluation is not None
                passes += ctx.evaluation.passed
                for score in ctx.evaluation.scores:
                    key = str(score.criterion)
                    lowest[key] = min(lowest.get(key, 1.0), score.score)
            verdict = "pass" if passes * 2 > REPEATS else "fail"
            results.append(
                (case["case"], case["expected"], f"{verdict} {passes}/{REPEATS}", lowest)
            )
    return results


@pytest.mark.asyncio
async def test_the_evaluator_agrees_with_human_verdicts(
    gpu_settings: Settings, tmp_path: Path
) -> None:
    results = await score_all(gpu_settings, tmp_path)
    for name, expected, got, scores in results:
        print(f"{name:22} expected={expected} got={got} {scores}")
    agreed = sum(got.startswith(expected) for _, expected, got, _ in results)
    let_through = [n for n, e, g, _ in results if e == "fail" and g.startswith("pass")]
    assert not let_through, f"bad takes that would reach the film: {let_through}"
    assert agreed >= len(results) - 1, f"only {agreed}/{len(results)} verdicts agree"
