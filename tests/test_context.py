"""ShotContext: immutability, history, and the retry signal."""

import pytest
from pydantic import ValidationError

from movie_director.pipeline import IllegalTransitionError, ShotContext, StageState
from movie_director.schemas import CriterionScore, EvaluationCriterion, EvaluationReport, Shot


def _ctx() -> ShotContext:
    return ShotContext(shot=Shot(id="s1", index=0, visual_prompt="rain on an empty street"))


def _report(*, passed: bool) -> EvaluationReport:
    return EvaluationReport(
        shot_id="s1",
        attempt=1,
        scores=(
            CriterionScore(
                criterion=EvaluationCriterion.BURNED_IN_TEXT, score=1.0 if passed else 0.1
            ),
        ),
    )


def test_starts_pending_on_attempt_one() -> None:
    ctx = _ctx()
    assert ctx.state is StageState.PENDING
    assert ctx.attempt == 1
    assert ctx.history == ()


def test_transition_returns_a_new_context_and_leaves_the_original_alone() -> None:
    ctx = _ctx()
    moved = ctx.transition_to(StageState.BINDING_ASSETS, stage="assets")
    assert moved is not ctx
    assert ctx.state is StageState.PENDING
    assert moved.state is StageState.BINDING_ASSETS


def test_transition_appends_exactly_one_record() -> None:
    ctx = _ctx().transition_to(StageState.BINDING_ASSETS, stage="assets", detail="why")
    assert len(ctx.history) == 1
    record = ctx.history[0]
    assert (record.source, record.target) == (StageState.PENDING, StageState.BINDING_ASSETS)
    assert record.stage == "assets"
    assert record.detail == "why"
    assert record.attempt == 1


def test_illegal_transition_names_both_states() -> None:
    with pytest.raises(IllegalTransitionError) as excinfo:
        _ctx().transition_to(StageState.ACCEPTED, stage="x")
    assert "pending" in str(excinfo.value)
    assert "accepted" in str(excinfo.value)


def test_needs_retry_is_false_without_an_evaluation() -> None:
    assert not _ctx().needs_retry


def test_needs_retry_follows_the_report() -> None:
    assert _ctx().with_artifacts(evaluation=_report(passed=False)).needs_retry
    assert not _ctx().with_artifacts(evaluation=_report(passed=True)).needs_retry


def test_begin_attempt_clears_artifacts_but_keeps_history_and_assets() -> None:
    ctx = (
        _ctx()
        .transition_to(StageState.BINDING_ASSETS, stage="assets")
        .with_artifacts(asset_digests={"character:lead": "sha256:abc"})
        .with_artifacts(evaluation=_report(passed=False))
    )
    retried = ctx.begin_attempt(2, 999)

    assert retried.attempt == 2
    assert retried.seed == 999
    assert retried.take is None
    assert retried.render is None
    assert retried.evaluation is None
    assert not retried.needs_retry
    assert retried.asset_digests == {"character:lead": "sha256:abc"}
    assert retried.history == ctx.history


def test_with_artifacts_leaves_unmentioned_fields_untouched() -> None:
    ctx = _ctx().with_artifacts(asset_digests={"a": "1"})
    assert ctx.with_artifacts(evaluation=_report(passed=True)).asset_digests == {"a": "1"}


def test_context_is_frozen() -> None:
    with pytest.raises(ValidationError):
        _ctx().state = StageState.ACCEPTED


def test_context_forbids_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ShotContext(shot=Shot(id="s1", index=0, visual_prompt="rain"), gpu_index=0)  # type: ignore[call-arg]
