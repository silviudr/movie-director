"""Take provenance, and the deliberate negative-prompt exemption."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from movie_director.schemas import RenderResult, Take


def _take(**overrides: object) -> Take:
    defaults: dict[str, object] = {
        "shot_id": "shot-001",
        "attempt": 1,
        "seed": 20260920,
        "model_id": "generator-v1",
        "resolved_visual_prompt": "a black sedan idles at the kerb, wipers beating",
        "asset_digests": {"character:marlowe": "sha256:abc123"},
    }
    return Take.model_validate(defaults | overrides)


def test_take_records_everything_needed_to_reproduce_a_render() -> None:
    take = _take()
    assert take.seed == 20260920
    assert take.model_id == "generator-v1"
    assert take.resolved_visual_prompt
    assert take.asset_digests == {"character:marlowe": "sha256:abc123"}
    assert take.created_at.tzinfo is not None


@pytest.mark.parametrize("missing", ["shot_id", "attempt", "seed", "model_id"])
def test_provenance_fields_are_required(missing: str) -> None:
    payload = {
        "shot_id": "shot-001",
        "attempt": 1,
        "seed": 1,
        "model_id": "generator-v1",
        "resolved_visual_prompt": "a quiet street",
    }
    del payload[missing]
    with pytest.raises(ValidationError):
        Take.model_validate(payload)


def test_resolved_visual_prompt_is_caption_checked() -> None:
    with pytest.raises(ValidationError, match="caption-safety invariant"):
        _take(resolved_visual_prompt="a sign reading CLOSED swings in the wind")


def test_negative_prompt_may_name_the_things_it_suppresses() -> None:
    """Regression guard for a deliberate design decision.

    A negative prompt's job is to name what must not appear, so it necessarily contains the very
    terms the caption-safety rules look for. It is a separate field precisely so the rules can
    stay strict on `resolved_visual_prompt`.
    """
    take = _take(negative_prompt="no subtitles, no captions, no on-screen text, no watermark")
    assert "subtitles" in take.negative_prompt


def test_take_is_frozen() -> None:
    take = _take()
    with pytest.raises(ValidationError):
        take.seed = 5


def test_negative_seed_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _take(seed=-1)


def test_attempt_is_one_based() -> None:
    with pytest.raises(ValidationError):
        _take(attempt=0)


def test_take_round_trips_unchanged() -> None:
    take = _take()
    assert Take.model_validate_json(take.model_dump_json()) == take


def test_render_result_requires_positive_duration() -> None:
    with pytest.raises(ValidationError):
        RenderResult(take=_take(), video_path=Path("out.mp4"), duration_seconds=0.0, has_audio=True)


def test_render_result_round_trips_unchanged() -> None:
    result = RenderResult(
        take=_take(), video_path=Path("out.mp4"), duration_seconds=12.0, has_audio=True
    )
    assert RenderResult.model_validate_json(result.model_dump_json()) == result
