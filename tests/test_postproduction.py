"""Loudness normalisation and stitching."""

import asyncio
from pathlib import Path

import pytest

from movie_director.adapters.ffmpeg import concat_clips, measure_loudness, normalise_loudness
from movie_director.stages.errors import StageError
from movie_director.stages.post import PostProduction
from movie_director.storage import RunLayout

FAKE_FFMPEG = Path(__file__).parent / "fixtures" / "fake_ffmpeg.py"


def _layout(tmp_path: Path) -> RunLayout:
    return RunLayout(output_root=tmp_path / "out", run_id="run-1")


def _clips(tmp_path: Path, count: int = 2, marker: str = "") -> list[tuple[int, str, Path]]:
    made: list[tuple[int, str, Path]] = []
    for index in range(count):
        clip = tmp_path / f"clip-{index}{marker}.mp4"
        clip.write_bytes(f"clip{index}".encode())
        made.append((index, f"shot-{index:03d}", clip))
    return made


@pytest.mark.asyncio
async def test_measurement_is_parsed_from_ffmpeg_stderr(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"x")
    measurement = await measure_loudness(clip, ffmpeg=FAKE_FFMPEG)
    assert measurement.input_i == "-19.65"
    assert measurement.target_offset == "0.31"


@pytest.mark.asyncio
async def test_correction_uses_the_measured_values(tmp_path: Path) -> None:
    """Two-pass: the second invocation must carry what the first measured."""
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"audio")
    measurement = await measure_loudness(clip, ffmpeg=FAKE_FFMPEG)
    out = await normalise_loudness(
        clip, tmp_path / "norm.mp4", ffmpeg=FAKE_FFMPEG, measurement=measurement
    )
    assert out.read_bytes() == b"NORM:audio"


@pytest.mark.asyncio
async def test_correction_pins_one_audio_format_and_the_video_length(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Clips are stream-copied into the reel, so every clip must share an audio format, and no
    clip's audio may outlast its video. The first real reel had 96 kHz and 32 kHz clips mixed
    in one AAC stream, and drifted out of sync."""
    recorded: list[tuple[str, ...]] = []
    original = asyncio.create_subprocess_exec

    async def capturing(*args: str, **kwargs: object) -> asyncio.subprocess.Process:
        recorded.append(tuple(args))
        return await original(*args, **kwargs)  # type: ignore[arg-type]

    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"audio")
    measurement = await measure_loudness(clip, ffmpeg=FAKE_FFMPEG)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", capturing)
    await normalise_loudness(
        clip, tmp_path / "norm.mp4", ffmpeg=FAKE_FFMPEG, measurement=measurement
    )

    (argv,) = recorded
    joined = " ".join(argv)
    assert "-ar 48000" in joined
    assert "-c:a aac" in joined
    assert "-shortest" in argv
    assert argv[argv.index("-af") + 1].endswith(",apad")


@pytest.mark.asyncio
async def test_concat_uses_stream_copy_when_it_works(tmp_path: Path) -> None:
    clips = [path for _, _, path in _clips(tmp_path)]
    reel = await concat_clips(
        clips, tmp_path / "reel.mp4", ffmpeg=FAKE_FFMPEG, list_path=tmp_path / "list.txt"
    )
    assert reel.read_bytes().startswith(b"REEL:copy:")
    assert b"clip0|clip1" in reel.read_bytes()


@pytest.mark.asyncio
async def test_concat_falls_back_to_re_encoding(tmp_path: Path) -> None:
    """A single odd clip must not end the run at its very last step."""
    clips = [path for _, _, path in _clips(tmp_path, marker="__CONCATFAIL__")]
    reel = await concat_clips(
        clips, tmp_path / "reel.mp4", ffmpeg=FAKE_FFMPEG, list_path=tmp_path / "list.txt"
    )
    assert reel.read_bytes().startswith(b"REEL:reencode:")


@pytest.mark.asyncio
async def test_concat_rejects_an_empty_list(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="empty list"):
        await concat_clips([], tmp_path / "reel.mp4", ffmpeg=FAKE_FFMPEG, list_path=tmp_path / "l")


@pytest.mark.asyncio
async def test_assemble_normalises_each_clip_then_joins(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    post = PostProduction(layout, ffmpeg=FAKE_FFMPEG)
    reel = await post.assemble(_clips(tmp_path, 3))

    assert reel == layout.reel_path
    assert reel.is_file()
    normalised = sorted(layout.normalised_dir.iterdir())
    assert [p.name for p in normalised] == [
        "000-shot-000.mp4",
        "001-shot-001.mp4",
        "002-shot-002.mp4",
    ]
    assert all(p.read_bytes().startswith(b"NORM:") for p in normalised)


@pytest.mark.asyncio
async def test_the_reel_is_built_from_normalised_clips_not_raw_ones(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    reel = await PostProduction(layout, ffmpeg=FAKE_FFMPEG).assemble(_clips(tmp_path, 2))
    assert reel.read_bytes().count(b"NORM:") == 2


@pytest.mark.asyncio
async def test_clips_are_assembled_in_shot_order_not_call_order(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    clips = _clips(tmp_path, 3)
    shuffled = [clips[2], clips[0], clips[1]]
    reel = await PostProduction(layout, ffmpeg=FAKE_FFMPEG).assemble(shuffled)
    body = reel.read_bytes()
    assert body.index(b"clip0") < body.index(b"clip1") < body.index(b"clip2")


@pytest.mark.asyncio
async def test_assembling_nothing_raises_a_useful_error(tmp_path: Path) -> None:
    with pytest.raises(StageError, match="every shot failed"):
        await PostProduction(_layout(tmp_path), ffmpeg=FAKE_FFMPEG).assemble([])
