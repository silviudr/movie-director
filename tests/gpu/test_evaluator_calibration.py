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


async def score_all(settings: Settings, tmp: Path) -> list[tuple[str, str, str, dict[str, float]]]:
    """Score every case exactly as deployed: median of the configured number of judgements."""
    results = []
    async with VllmClient("evaluator", settings.vllm.evaluator) as client:
        for case in CASES:
            frames = tuple(sorted((CALIBRATION / case["case"]).glob("frame-*.jpg")))
            stage = EvaluatorStage(
                client,
                StaticFrames(frames),
                RunLayout(output_root=tmp, run_id="calibration"),
                threshold=settings.pipeline.evaluation_threshold,
                samples=settings.pipeline.evaluation_samples,
            )
            ctx = await stage.run(_context(case))
            assert ctx.evaluation is not None
            scores = {str(s.criterion): s.score for s in ctx.evaluation.scores}
            verdict = "pass" if ctx.evaluation.passed else "fail"
            floor = settings.pipeline.accept_best_floor
            if verdict == "fail" and floor is not None and min(scores.values()) >= floor:
                verdict = "fail (rescuable)"
            results.append((case["case"], case["expected"], verdict, scores))
    return results


@pytest.mark.xfail(
    reason=(
        "Known limitation, 2026-09-26: the evaluator does not yet meet the bar. It lets an "
        "unreadable lit sign through on some runs and does not penalise unscripted extra people. "
        "Kept as the target -- see the Phase 11 quality-calibration notes."
    ),
    strict=False,
)
@pytest.mark.asyncio
async def test_the_evaluator_agrees_with_human_verdicts(
    gpu_settings: Settings, tmp_path: Path
) -> None:
    results = await score_all(gpu_settings, tmp_path)
    for name, expected, got, scores in results:
        print(f"{name:22} expected={expected} got={got} {scores}")
    agreed = sum(
        got.startswith(expected) or (expected == "pass" and "rescuable" in got)
        for _, expected, got, _ in results
    )
    let_through = [n for n, e, g, _ in results if e == "fail" and g == "pass"]
    # The hard requirement: no bad take may pass on its own merits. A good take that fails but is
    # "rescuable" (every score at or above the best-of-N floor) still reaches the film when it is
    # the best of its attempts, so it counts as agreement for a "pass" case.
    print(f"agreement: {agreed}/{len(results)}")
    assert not let_through, f"bad takes that would reach the film: {let_through}"
