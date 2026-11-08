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


class ScoredEvaluatingStage(RecordingStage):
    """Rejects every attempt, with a chosen lowest score per attempt."""

    def __init__(
        self, lowest_by_attempt: dict[int, float], text_by_attempt: dict[int, float] | None = None
    ) -> None:
        super().__init__("evaluator", StageState.EVALUATING)
        self.lowest_by_attempt = lowest_by_attempt
        self.text_by_attempt = text_by_attempt or {}

    async def run(self, ctx: ShotContext) -> ShotContext:
        from movie_director.schemas import CriterionScore, EvaluationCriterion, EvaluationReport

        ctx = await super().run(ctx)
        low = self.lowest_by_attempt[ctx.attempt]
        text = self.text_by_attempt.get(ctx.attempt, 1.0)
        report = EvaluationReport(
            shot_id=ctx.shot.id,
            attempt=ctx.attempt,
            threshold=0.7,
            scores=(
                CriterionScore(criterion=EvaluationCriterion.VISUAL_ARTIFACTS, score=low),
                CriterionScore(criterion=EvaluationCriterion.BURNED_IN_TEXT, score=text),
            ),
        )
        return ctx.with_artifacts(evaluation=report)


def _best_of_pipeline(lows: dict[int, float], floor: float | None) -> Pipeline:
    return Pipeline(
        (
            AssetBindingStage("assets", StageState.BINDING_ASSETS),
            GeneratingStage("generator", StageState.GENERATING, exclusive=True, retry_entry=True),
            ScoredEvaluatingStage(lows),
        ),
        retry_policy=RetryPolicy(max_attempts=3, accept_best_floor=floor),
    )


@pytest.mark.asyncio
async def test_exhaustion_keeps_the_best_take_when_it_clears_the_floor() -> None:
    ctx = await _best_of_pipeline({1: 0.4, 2: 0.6, 3: 0.5}, floor=0.3).run_shot(
        _shot(), base_seed=7
    )
    assert ctx.state is StageState.ACCEPTED
    assert ctx.attempt == 2, "the best take was the second one"
    assert ctx.take is not None
    assert ctx.take.attempt == 2
    assert ctx.seed == ctx.take.seed
    assert "accepted best of 3: attempt 2" in ctx.history[-1].detail


@pytest.mark.asyncio
async def test_exhaustion_still_fails_when_every_take_is_below_the_floor() -> None:
    ctx = await _best_of_pipeline({1: 0.1, 2: 0.2, 3: 0.15}, floor=0.3).run_shot(_shot())
    assert ctx.state is StageState.FAILED


@pytest.mark.asyncio
async def test_without_a_floor_exhaustion_fails_as_before() -> None:
    ctx = await _best_of_pipeline({1: 0.6, 2: 0.6, 3: 0.6}, floor=None).run_shot(_shot())
    assert ctx.state is StageState.FAILED


@pytest.mark.asyncio
async def test_a_take_that_passes_outright_is_never_second_guessed() -> None:
    ctx = await Pipeline(
        _stages(reject_attempts=1), retry_policy=RetryPolicy(max_attempts=3, accept_best_floor=0.3)
    ).run_shot(_shot())
    assert ctx.state is StageState.ACCEPTED
    assert "accepted best" not in ctx.history[-1].detail


@pytest.mark.asyncio
async def test_a_take_with_visible_text_is_never_rescued() -> None:
    """Principle 2 is a hard gate: best-of-N never keeps a take that rendered text, even when that
    take outranks every other one -- it picks the best take among those that passed the gate."""
    pipeline = Pipeline(
        (
            AssetBindingStage("assets", StageState.BINDING_ASSETS),
            GeneratingStage("generator", StageState.GENERATING, exclusive=True, retry_entry=True),
            # Attempt 1 ranks highest (lowest score 0.45) but failed the text gate.
            ScoredEvaluatingStage({1: 0.9, 2: 0.38, 3: 0.38}, text_by_attempt={1: 0.45}),
        ),
        retry_policy=RetryPolicy(max_attempts=3, accept_best_floor=0.35),
    )
    ctx = await pipeline.run_shot(_shot(), base_seed=7)
    assert ctx.state is StageState.ACCEPTED
    assert ctx.take is not None
    assert ctx.take.attempt == 2, "the best take that passed the text gate; ties go to the earlier"


@pytest.mark.asyncio
async def test_when_every_take_shows_text_the_shot_fails() -> None:
    pipeline = Pipeline(
        (
            AssetBindingStage("assets", StageState.BINDING_ASSETS),
            GeneratingStage("generator", StageState.GENERATING, exclusive=True, retry_entry=True),
            ScoredEvaluatingStage(
                {1: 0.9, 2: 0.9, 3: 0.9}, text_by_attempt={1: 0.4, 2: 0.4, 3: 0.4}
            ),
        ),
        retry_policy=RetryPolicy(max_attempts=3, accept_best_floor=0.35),
    )
    assert (await pipeline.run_shot(_shot())).state is StageState.FAILED


@pytest.mark.asyncio
async def test_each_shot_is_reported_the_moment_it_settles() -> None:
    """A best-of-N decision must be recordable before the run ends: an overnight run that dies on
    a later shot used to lose every earlier best-of-N marker."""
    seen: list[str] = []
    await Pipeline(_stages(), max_concurrent_shots=1).run(
        [_shot(0), _shot(1)], on_settled=lambda ctx: seen.append(f"{ctx.shot.id}:{ctx.state}")
    )
    assert seen == ["s0:accepted", "s1:accepted"]
