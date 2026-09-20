"""The ffmpeg adapter, against executable stand-ins.

Tests do not require ffmpeg on the machine: `paths.ffmpeg` and `paths.ffprobe` are settings, so
pointing them at a fake script is the supported configuration, not a trick.
"""

import asyncio
from pathlib import Path

import pytest

from movie_director.adapters.errors import FfmpegError
from movie_director.adapters.ffmpeg import (
    FfmpegKeyframeExtractor,
    extract_keyframes,
    keyframe_fractions,
    probe_duration,
)

FIXTURES = Path(__file__).parent / "fixtures"
FAKE_FFMPEG = FIXTURES / "fake_ffmpeg.py"
FAKE_FFPROBE = FIXTURES / "fake_ffprobe.py"


def _clip(tmp_path: Path, name: str = "clip.mp4") -> Path:
    clip = tmp_path / name
    clip.write_bytes(b"not really a video")
    return clip


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (1, (0.5,)),
        (2, (0.05, 0.95)),
        (3, (0.05, 0.5, 0.95)),
    ],
)
def test_fractions_are_evenly_spaced(count: int, expected: tuple[float, ...]) -> None:
    assert tuple(round(f, 3) for f in keyframe_fractions(count)) == expected


def test_fractions_never_touch_the_start_or_the_end() -> None:
    """Seeking to the final frame is unreliable; the first frame of a fade says little."""
    for count in range(1, 8):
        fractions = keyframe_fractions(count)
        assert all(0.0 < f < 1.0 for f in fractions)


def test_a_zero_keyframe_count_is_rejected() -> None:
    with pytest.raises(ValueError, match="must be >= 1"):
        keyframe_fractions(0)


@pytest.mark.asyncio
async def test_duration_is_probed(tmp_path: Path) -> None:
    assert await probe_duration(_clip(tmp_path), ffprobe=FAKE_FFPROBE) == 12.0


@pytest.mark.asyncio
async def test_an_unparseable_duration_raises_rather_than_defaulting(tmp_path: Path) -> None:
    clip = _clip(tmp_path, "__BADDURATION__.mp4")
    with pytest.raises(FfmpegError, match="could not parse duration"):
        await probe_duration(clip, ffprobe=FAKE_FFPROBE)


@pytest.mark.asyncio
async def test_a_failing_probe_raises_with_stderr(tmp_path: Path) -> None:
    clip = _clip(tmp_path, "__PROBEFAIL__.mp4")
    with pytest.raises(FfmpegError, match="could not open input"):
        await probe_duration(clip, ffprobe=FAKE_FFPROBE)


@pytest.mark.asyncio
async def test_the_requested_number_of_keyframes_is_produced(tmp_path: Path) -> None:
    frames = await extract_keyframes(
        _clip(tmp_path),
        ffmpeg=FAKE_FFMPEG,
        ffprobe=FAKE_FFPROBE,
        count=3,
        into=tmp_path / "keyframes",
    )
    assert len(frames) == 3
    assert [f.name for f in frames] == ["frame-00.png", "frame-01.png", "frame-02.png"]
    assert all(f.is_file() for f in frames)


@pytest.mark.asyncio
async def test_keyframes_are_sampled_across_the_clip(tmp_path: Path) -> None:
    """The fake records the timestamp it was asked for, so sampling points are assertable."""
    frames = await extract_keyframes(
        _clip(tmp_path),
        ffmpeg=FAKE_FFMPEG,
        ffprobe=FAKE_FFPROBE,
        count=3,
        into=tmp_path / "keyframes",
    )
    stamps = [float(f.read_bytes().split(b"t=")[1]) for f in frames]
    assert stamps == [0.6, 6.0, 11.4]  # 5%, 50%, 95% of 12 seconds
    assert stamps == sorted(stamps)


@pytest.mark.asyncio
async def test_a_failing_ffmpeg_raises_with_stderr(tmp_path: Path) -> None:
    clip = _clip(tmp_path, "__FFFAIL__.mp4")
    with pytest.raises(FfmpegError, match="Invalid data found"):
        await extract_keyframes(
            clip, ffmpeg=FAKE_FFMPEG, ffprobe=FAKE_FFPROBE, count=1, into=tmp_path / "k"
        )


@pytest.mark.asyncio
async def test_the_command_is_a_fixed_argv_with_no_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: list[tuple[str, ...]] = []
    original = asyncio.create_subprocess_exec

    async def capturing(*args: str, **kwargs: object) -> asyncio.subprocess.Process:
        recorded.append(tuple(args))
        return await original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", capturing)
    await extract_keyframes(
        _clip(tmp_path), ffmpeg=FAKE_FFMPEG, ffprobe=FAKE_FFPROBE, count=1, into=tmp_path / "k"
    )

    probe, extract = recorded
    assert probe[0] == str(FAKE_FFPROBE)
    assert extract[0] == str(FAKE_FFMPEG)
    assert "-nostdin" in extract
    assert all(isinstance(arg, str) for arg in extract)


@pytest.mark.asyncio
async def test_the_extractor_protocol_implementation_works(tmp_path: Path) -> None:
    extractor = FfmpegKeyframeExtractor(ffmpeg=FAKE_FFMPEG, ffprobe=FAKE_FFPROBE, count=2)
    frames = await extractor.extract(_clip(tmp_path), into=tmp_path / "k")
    assert len(frames) == 2
