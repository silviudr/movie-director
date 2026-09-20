"""The runner: transitions, retries, faults, and concurrency -- all without hardware."""

import pytest

from movie_director.pipeline import (
    Pipeline,
    PipelineError,
    RetryPolicy,
    ShotContext,
    StageState,
)
from movie_director.schemas import Shot
from tests.stubs import (
    AssetBindingStage,
    EvaluatingStage,
    ExplodingStage,
    GeneratingStage,
    OverlapProbe,
    RecordingStage,
)


def _shot(index: int = 0) -> Shot:
    return Shot(
        id=f"s{index}", index=index, visual_prompt="a black sedan idles at the kerb in the rain"
    )


def _stages(
    *, reject_attempts: int = 0
) -> tuple[AssetBindingStage, GeneratingStage, EvaluatingStage]:
    return (
        AssetBindingStage("assets", StageState.BINDING_ASSETS),
        GeneratingStage("generator", StageState.GENERATING, exclusive=True, retry_entry=True),
        EvaluatingStage("evaluator", StageState.EVALUATING, reject_attempts=reject_attempts),
    )


def _path(ctx: ShotContext) -> list[str]:
    return [str(record.target) for record in ctx.history]


@pytest.mark.asyncio
async def test_happy_path_reaches_accepted_with_the_expected_transitions() -> None:
    ctx = await Pipeline(_stages()).run_shot(_shot(), base_seed=42)
    assert ctx.state is StageState.ACCEPTED
    assert _path(ctx) == ["binding_assets", "generating", "evaluating", "accepted"]
    assert ctx.attempt == 1
    assert ctx.seed == 42
    assert ctx.take is not None
    assert ctx.render is not None


@pytest.mark.asyncio
async def test_a_raising_stage_fails_the_shot_without_propagating() -> None:
    stages = (
        AssetBindingStage("assets", StageState.BINDING_ASSETS),
        ExplodingStage("generator", StageState.GENERATING, message="cuda oom"),
        EvaluatingStage("evaluator", StageState.EVALUATING),
    )
    stages[1].retry_entry = True
    ctx = await Pipeline(stages).run_shot(_shot())

    assert ctx.state is StageState.FAILED
    detail = ctx.history[-1].detail
    assert "generator" in detail
    assert "s0" in detail
    assert "attempt 1" in detail
    assert "cuda oom" in detail


@pytest.mark.asyncio
async def test_rejected_once_then_accepted_on_the_second_attempt() -> None:
    assets, generator, evaluator = _stages(reject_attempts=1)
    ctx = await Pipeline((assets, generator, evaluator)).run_shot(_shot(), base_seed=42)

    assert ctx.state is StageState.ACCEPTED
    assert ctx.attempt == 2
    assert generator.calls == 2
    assert "generating" in _path(ctx)[2:], "history must show re-entry into generating"
    assert _path(ctx)[-1] == "accepted"


@pytest.mark.asyncio
async def test_retry_uses_a_different_seed() -> None:
    _, generator, _ = stages = _stages(reject_attempts=1)
    await Pipeline(stages).run_shot(_shot(), base_seed=42)
    assert generator.seeds[0] == 42
    assert generator.seeds[1] != 42


@pytest.mark.asyncio
async def test_retry_re_enters_at_the_retry_stage_not_the_start() -> None:
    """Asset binding is upstream of the retry entry, so it must run once across two attempts."""
    assets, generator, _ = stages = _stages(reject_attempts=1)
    await Pipeline(stages).run_shot(_shot())
    assert assets.calls == 1
    assert generator.calls == 2


@pytest.mark.asyncio
async def test_history_records_the_evaluating_to_generating_edge() -> None:
    ctx = await Pipeline(_stages(reject_attempts=1)).run_shot(_shot())
    edges = [(str(r.source), str(r.target)) for r in ctx.history]
    assert ("evaluating", "generating") in edges


@pytest.mark.asyncio
async def test_retry_exhaustion_fails_after_exactly_max_attempts() -> None:
    _, generator, _ = stages = _stages(reject_attempts=99)
    ctx = await Pipeline(stages, retry_policy=RetryPolicy(max_attempts=3)).run_shot(_shot())

    assert ctx.state is StageState.FAILED
    assert ctx.attempt == 3
    assert generator.calls == 3
    assert "rejected on all 3" in ctx.history[-1].detail


@pytest.mark.asyncio
async def test_a_single_attempt_policy_fails_immediately_on_rejection() -> None:
    ctx = await Pipeline(
        _stages(reject_attempts=99), retry_policy=RetryPolicy(max_attempts=1)
    ).run_shot(_shot())
    assert ctx.state is StageState.FAILED
    assert ctx.attempt == 1


@pytest.mark.asyncio
async def test_exclusive_stages_never_overlap_while_others_do() -> None:
    exclusive = OverlapProbe("generator", StageState.GENERATING, exclusive=True, retry_entry=True)
    shared = OverlapProbe("assets", StageState.BINDING_ASSETS, exclusive=False)
    pipeline = Pipeline(
        (shared, exclusive, EvaluatingStage("evaluator", StageState.EVALUATING)),
        max_concurrent_shots=4,
    )

    await pipeline.run([_shot(i) for i in range(4)])

    assert exclusive.peak == 1, "two shots entered the generator at once -- that is an OOM"
    assert shared.peak > 1, "non-exclusive stages should overlap, or concurrency buys nothing"


@pytest.mark.asyncio
async def test_concurrency_is_bounded_by_max_concurrent_shots() -> None:
    probe = OverlapProbe("assets", StageState.BINDING_ASSETS)
    pipeline = Pipeline(
        (
            probe,
            GeneratingStage("generator", StageState.GENERATING, retry_entry=True),
            EvaluatingStage("evaluator", StageState.EVALUATING),
        ),
        max_concurrent_shots=2,
    )
    await pipeline.run([_shot(i) for i in range(8)])
    assert probe.peak <= 2


@pytest.mark.asyncio
async def test_one_failing_shot_does_not_stop_the_others() -> None:
    class SelectivelyExploding(RecordingStage):
        async def run(self, ctx: ShotContext) -> ShotContext:
            await super().run(ctx)
            if ctx.shot.id == "s1":
                msg = "unlucky shot"
                raise RuntimeError(msg)
            return ctx

    stages = (
        SelectivelyExploding("assets", StageState.BINDING_ASSETS),
        GeneratingStage("generator", StageState.GENERATING, retry_entry=True),
        EvaluatingStage("evaluator", StageState.EVALUATING),
    )
    report = await Pipeline(stages, max_concurrent_shots=3).run([_shot(i) for i in range(4)])

    assert report.total == 4
    assert len(report.accepted) == 3
    assert len(report.failed) == 1
    assert report.failed[0].shot.id == "s1"
    assert not report.all_accepted


@pytest.mark.asyncio
async def test_report_preserves_input_order() -> None:
    report = await Pipeline(_stages(), max_concurrent_shots=4).run([_shot(i) for i in range(5)])
    assert [c.shot.id for c in report.accepted] == ["s0", "s1", "s2", "s3", "s4"]
    assert report.all_accepted


def test_construction_rejects_an_empty_pipeline() -> None:
    with pytest.raises(PipelineError, match="at least one stage"):
        Pipeline(())


def test_construction_rejects_no_retry_entry() -> None:
    stages = (
        AssetBindingStage("assets", StageState.BINDING_ASSETS),
        GeneratingStage("generator", StageState.GENERATING),
        EvaluatingStage("evaluator", StageState.EVALUATING),
    )
    with pytest.raises(PipelineError, match="exactly one stage must set retry_entry"):
        Pipeline(stages)


def test_construction_rejects_several_retry_entries() -> None:
    stages = (
        AssetBindingStage("assets", StageState.BINDING_ASSETS, retry_entry=True),
        GeneratingStage("generator", StageState.GENERATING, retry_entry=True),
        EvaluatingStage("evaluator", StageState.EVALUATING),
    )
    with pytest.raises(PipelineError, match="found 2"):
        Pipeline(stages)


def test_construction_rejects_an_illegal_stage_order() -> None:
    """Generating cannot follow Pending directly -- assets must be bound first."""
    stages = (
        GeneratingStage("generator", StageState.GENERATING, retry_entry=True),
        EvaluatingStage("evaluator", StageState.EVALUATING),
    )
    with pytest.raises(PipelineError, match="not reachable from"):
        Pipeline(stages)


def test_construction_rejects_zero_concurrency() -> None:
    with pytest.raises(PipelineError, match="max_concurrent_shots"):
        Pipeline(_stages(), max_concurrent_shots=0)
