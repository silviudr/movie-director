"""The evaluator's verdict, and the arithmetic that drives the retry loop."""

import pytest
from pydantic import ValidationError

from movie_director.schemas import CriterionScore, EvaluationCriterion, EvaluationReport


def _report(*scores: CriterionScore, threshold: float = 0.7) -> EvaluationReport:
    return EvaluationReport(shot_id="shot-001", attempt=1, scores=scores, threshold=threshold)


def test_report_passes_when_every_score_clears_the_threshold() -> None:
    report = _report(
        CriterionScore(criterion=EvaluationCriterion.CHARACTER_CONSISTENCY, score=0.9),
        CriterionScore(criterion=EvaluationCriterion.BURNED_IN_TEXT, score=1.0),
    )
    assert report.passed
    assert report.failed_criteria == ()


def test_report_fails_and_names_the_criterion_below_threshold() -> None:
    report = _report(
        CriterionScore(criterion=EvaluationCriterion.CHARACTER_CONSISTENCY, score=0.9),
        CriterionScore(criterion=EvaluationCriterion.BURNED_IN_TEXT, score=0.2),
    )
    assert not report.passed
    assert report.failed_criteria == (EvaluationCriterion.BURNED_IN_TEXT,)


def test_score_exactly_at_threshold_passes() -> None:
    report = _report(
        CriterionScore(criterion=EvaluationCriterion.LIGHTING_CONTINUITY, score=0.7),
        threshold=0.7,
    )
    assert report.passed


def test_empty_scores_pass_vacuously() -> None:
    assert _report().passed


def test_duplicate_criteria_are_rejected() -> None:
    with pytest.raises(ValidationError, match="duplicate criteria"):
        _report(
            CriterionScore(criterion=EvaluationCriterion.VISUAL_ARTIFACTS, score=0.9),
            CriterionScore(criterion=EvaluationCriterion.VISUAL_ARTIFACTS, score=0.4),
        )


@pytest.mark.parametrize("score", [-0.1, 1.1, 2.0])
def test_scores_outside_the_unit_interval_are_rejected(score: float) -> None:
    with pytest.raises(ValidationError):
        CriterionScore(criterion=EvaluationCriterion.VISUAL_ARTIFACTS, score=score)


def test_burned_in_text_is_a_first_class_criterion() -> None:
    """Principle 2: the invariant is checked after rendering, not only before."""
    assert EvaluationCriterion.BURNED_IN_TEXT in set(EvaluationCriterion)


def test_report_round_trips_unchanged() -> None:
    report = _report(CriterionScore(criterion=EvaluationCriterion.BURNED_IN_TEXT, score=1.0))
    assert EvaluationReport.model_validate_json(report.model_dump_json()) == report
