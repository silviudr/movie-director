"""The on-disk layout adopted in Phase 8."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from movie_director.schemas import Take
from movie_director.storage import RunLayout, new_run_id


def _layout(tmp_path: Path) -> RunLayout:
    return RunLayout(output_root=tmp_path, run_id="20260920T101500Z-ab12cd")


def _take() -> Take:
    return Take(
        shot_id="scene-001-shot-000",
        attempt=1,
        seed=42,
        model_id="test-generator",
        resolved_visual_prompt="rain-slicked street reflects the streetlight",
        negative_prompt="subtitles, captions",
        asset_digests={"reference_image:marlowe:a.png": "sha256:abc"},
    )


def test_paths_nest_run_shot_take(tmp_path: Path) -> None:
    clip = _layout(tmp_path).clip_path("scene-001-shot-000", 42)
    assert clip.relative_to(tmp_path).parts == (
        "runs",
        "20260920t101500z-ab12cd",
        "shots",
        "scene-001-shot-000",
        "takes",
        "42",
        "clip.mp4",
    )


def test_job_and_sidecar_sit_beside_the_clip(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    clip = layout.clip_path("s0", 7)
    assert layout.job_path("s0", 7).parent == clip.parent
    assert layout.sidecar_path("s0", 7).parent == clip.parent


def test_different_seeds_get_different_take_directories(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    assert layout.take_dir("s0", 1) != layout.take_dir("s0", 2)


@pytest.mark.parametrize("hostile", ["../../etc/passwd", "..", "/absolute/path", "a/b/c"])
def test_a_hostile_shot_id_cannot_escape_the_run_directory(tmp_path: Path, hostile: str) -> None:
    layout = _layout(tmp_path)
    resolved = layout.shot_dir(hostile).resolve()
    assert resolved.is_relative_to(layout.run_dir.resolve())


def test_ensure_take_dir_creates_the_tree(tmp_path: Path) -> None:
    directory = _layout(tmp_path).ensure_take_dir("s0", 42)
    assert directory.is_dir()


def test_sidecar_round_trips(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    take = _take()
    path = layout.write_sidecar(take)
    assert path.name == "take.json"
    assert Take.model_validate_json(path.read_text()) == take


def test_sidecar_lands_in_its_own_take_directory(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    take = _take()
    assert layout.write_sidecar(take).parent == layout.take_dir(take.shot_id, take.seed)


def test_run_ids_are_sortable_and_unique() -> None:
    ids = [new_run_id() for _ in range(5)]
    assert len(set(ids)) == 5
    assert sorted(ids) == sorted(ids, key=str)


def test_layout_is_frozen(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    with pytest.raises(ValidationError):
        layout.run_id = "other"
