"""Scene ordering: a dropped or duplicated shot must not silently reorder the cut."""

import pytest
from pydantic import ValidationError

from movie_director.schemas import Scene, Shot


def _shot(index: int, duration: float = 12.0) -> Shot:
    return Shot(
        id=f"shot-{index:03d}",
        index=index,
        visual_prompt="rain-slicked street reflects the streetlight",
        duration_seconds=duration,
    )


def _scene(*shots: Shot) -> Scene:
    return Scene(id="scene-001", title="Cold Open", source_text="INT. LOBBY - NIGHT", shots=shots)


def test_contiguous_indices_are_accepted() -> None:
    scene = _scene(_shot(0), _shot(1), _shot(2))
    assert [s.index for s in scene.shots] == [0, 1, 2]


def test_total_duration_sums_the_shots() -> None:
    scene = _scene(_shot(0, 12.0), _shot(1, 8.0), _shot(2, 4.5))
    assert scene.total_duration_seconds == pytest.approx(24.5)


def test_empty_scene_has_zero_duration() -> None:
    assert _scene().total_duration_seconds == 0.0


def test_duplicate_indices_are_rejected() -> None:
    with pytest.raises(ValidationError, match="unique and contiguous"):
        _scene(_shot(0), _shot(0))


def test_gap_in_indices_is_rejected() -> None:
    with pytest.raises(ValidationError, match="unique and contiguous"):
        _scene(_shot(0), _shot(2))


def test_indices_not_starting_at_zero_are_rejected() -> None:
    with pytest.raises(ValidationError, match="unique and contiguous"):
        _scene(_shot(1), _shot(2))


def test_out_of_order_shots_are_rejected() -> None:
    with pytest.raises(ValidationError, match="unique and contiguous"):
        _scene(_shot(1), _shot(0))


def test_scene_round_trips_unchanged() -> None:
    scene = _scene(_shot(0), _shot(1))
    assert Scene.model_validate_json(scene.model_dump_json()) == scene
