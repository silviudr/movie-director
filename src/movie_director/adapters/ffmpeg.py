"""Pulling still frames out of a rendered clip.

Fixed argv and no shell, like the generator. The binaries come from settings, so a machine with
ffmpeg somewhere unusual -- or a test pointing at a stand-in -- needs no code change.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from pathlib import Path
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from movie_director.adapters.errors import FfmpegError

__all__ = [
    "FfmpegKeyframeExtractor",
    "KeyframeExtractor",
    "LoudnessMeasurement",
    "concat_clips",
    "downscale_image",
    "extract_keyframes",
    "keyframe_fractions",
    "measure_loudness",
    "normalise_loudness",
    "probe_duration",
]

_FIRST_FRACTION = 0.05
_LAST_FRACTION = 0.95


async def _run(argv: list[str], *, timeout_seconds: float) -> tuple[str, str]:
    """Run a command with a fixed argument vector, capturing both streams."""
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout_seconds)
    except TimeoutError:
        process.kill()
        with contextlib.suppress(ProcessLookupError):
            await process.wait()
        raise FfmpegError(argv[0], -1, f"timed out after {timeout_seconds:g}s") from None

    if process.returncode:
        raise FfmpegError(argv[0], process.returncode, stderr.decode(errors="replace"))
    return stdout.decode(errors="replace"), stderr.decode(errors="replace")


async def probe_duration(clip: Path, *, ffprobe: Path, timeout_seconds: float = 30.0) -> float:
    """Read a clip's real duration in seconds.

    Probed rather than taken from `RenderResult.duration_seconds`, which records the *intended*
    length. The file on disk is what has to be seeked into, and a generator returning something
    slightly shorter would otherwise make the final keyframe extraction fail.
    """
    stdout, _ = await _run(
        [
            str(ffprobe),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(clip),
        ],
        timeout_seconds=timeout_seconds,
    )
    raw = stdout.strip()
    try:
        duration = float(raw)
    except ValueError as exc:
        raise FfmpegError(str(ffprobe), 0, f"could not parse duration from {raw!r}") from exc
    if duration <= 0:
        raise FfmpegError(str(ffprobe), 0, f"reported a non-positive duration: {duration}")
    return duration


def keyframe_fractions(count: int) -> tuple[float, ...]:
    """Evenly spaced sampling points, never at 0 or the exact end.

    Seeking to the final frame is unreliable, and the first frame of a fade-in says little about
    whether a character holds together.
    """
    if count < 1:
        msg = f"keyframe count must be >= 1, got {count}"
        raise ValueError(msg)
    if count == 1:
        return (0.5,)
    step = (_LAST_FRACTION - _FIRST_FRACTION) / (count - 1)
    return tuple(_FIRST_FRACTION + step * n for n in range(count))


async def extract_keyframes(
    clip: Path,
    *,
    ffmpeg: Path,
    ffprobe: Path,
    count: int,
    into: Path,
    timeout_seconds: float = 60.0,
) -> tuple[Path, ...]:
    """Write `count` stills sampled across `clip`, returning their paths in order."""
    duration = await probe_duration(clip, ffprobe=ffprobe, timeout_seconds=timeout_seconds)
    await asyncio.to_thread(into.mkdir, parents=True, exist_ok=True)

    frames: list[Path] = []
    for index, fraction in enumerate(keyframe_fractions(count)):
        out = into / f"frame-{index:02d}.png"
        await _run(
            [
                str(ffmpeg),
                "-nostdin",
                "-y",
                "-ss",
                f"{duration * fraction:.3f}",
                "-i",
                str(clip),
                "-frames:v",
                "1",
                str(out),
            ],
            timeout_seconds=timeout_seconds,
        )
        frames.append(out)
    return tuple(frames)


@runtime_checkable
class KeyframeExtractor(Protocol):
    """Given a clip and a destination, produce stills."""

    async def extract(self, clip: Path, *, into: Path) -> tuple[Path, ...]:
        """Return the extracted frame paths, in order."""
        ...


class FfmpegKeyframeExtractor:
    """The ffmpeg-backed extractor."""

    def __init__(
        self, *, ffmpeg: Path, ffprobe: Path, count: int = 3, timeout_seconds: float = 60.0
    ) -> None:
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.count = count
        self.timeout_seconds = timeout_seconds

    async def extract(self, clip: Path, *, into: Path) -> tuple[Path, ...]:
        return await extract_keyframes(
            clip,
            ffmpeg=self.ffmpeg,
            ffprobe=self.ffprobe,
            count=self.count,
            into=into,
            timeout_seconds=self.timeout_seconds,
        )


REEL_AUDIO_ARGS = ("-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k")
"""One audio format for every normalised clip, so they can be stream-copied into one reel."""


class LoudnessMeasurement(BaseModel):
    """What the first `loudnorm` pass measured, fed into the second."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    input_i: str
    input_tp: str
    input_lra: str
    input_thresh: str
    target_offset: str


_JSON_OBJECT = re.compile(r"\{[^{}]*\}", re.DOTALL)


async def measure_loudness(
    clip: Path, *, ffmpeg: Path, timeout_seconds: float = 120.0
) -> LoudnessMeasurement:
    """First pass of EBU R128 normalisation.

    ffmpeg prints the measurement as a JSON object on stderr, after its usual banner, so the
    object is located rather than the whole stream parsed.
    """
    _, stderr = await _run(
        [
            str(ffmpeg),
            "-nostdin",
            "-i",
            str(clip),
            "-af",
            "loudnorm=print_format=json",
            "-f",
            "null",
            "-",
        ],
        timeout_seconds=timeout_seconds,
    )
    matches = _JSON_OBJECT.findall(stderr)
    for candidate in reversed(matches):
        try:
            payload = json.loads(candidate)
        except ValueError:
            continue
        if "input_i" in payload:
            return LoudnessMeasurement.model_validate(payload)
    raise FfmpegError(str(ffmpeg), 0, f"no loudnorm measurement found in output:\n{stderr[-500:]}")


async def normalise_loudness(
    clip: Path,
    destination: Path,
    *,
    ffmpeg: Path,
    measurement: LoudnessMeasurement,
    target_i: float = -16.0,
    target_tp: float = -1.5,
    target_lra: float = 11.0,
    timeout_seconds: float = 120.0,
) -> Path:
    """Second pass, applying the measured values so shot-to-shot levels actually match.

    The audio format is pinned, and the audio is padded or cut to the video's length. Both are
    needed by the stream-copy concat that follows. loudnorm resamples internally, so with no fixed
    rate, clips from one model came out at 96 kHz or 32 kHz. Copied into one stream, they gave a
    reel whose AAC most players reject ("scalefactor bands ... exceeds limit") from the first
    32 kHz clip on. Each clip's audio also ran up to 0.1 s past its video, which added up to
    audible drift across 19 clips. Found on the first real reel.
    """
    await asyncio.to_thread(destination.parent.mkdir, parents=True, exist_ok=True)
    filt = (
        f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"
        f":measured_I={measurement.input_i}"
        f":measured_TP={measurement.input_tp}"
        f":measured_LRA={measurement.input_lra}"
        f":measured_thresh={measurement.input_thresh}"
        f":offset={measurement.target_offset}"
        f":linear=true:print_format=summary"
        ",apad"
    )
    await _run(
        [
            str(ffmpeg),
            "-nostdin",
            "-y",
            "-i",
            str(clip),
            "-af",
            filt,
            *REEL_AUDIO_ARGS,
            "-shortest",
            str(destination),
        ],
        timeout_seconds=timeout_seconds,
    )
    return destination


async def concat_clips(
    clips: list[Path],
    destination: Path,
    *,
    ffmpeg: Path,
    list_path: Path,
    timeout_seconds: float = 300.0,
) -> Path:
    """Join clips into one file.

    Stream copy first: one model produced every clip, so they almost always share a codec and the
    copy is instant and lossless. Re-encode only if that fails, rather than ending a run at its
    very last step.
    """
    if not clips:
        msg = "cannot concatenate an empty list of clips"
        raise ValueError(msg)

    await asyncio.to_thread(list_path.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(
        list_path.write_text,
        "".join(f"file '{clip.resolve()}'\n" for clip in clips),
    )
    await asyncio.to_thread(destination.parent.mkdir, parents=True, exist_ok=True)

    copy_argv = [
        str(ffmpeg),
        "-nostdin",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_path),
        "-c",
        "copy",
        str(destination),
    ]
    try:
        await _run(copy_argv, timeout_seconds=timeout_seconds)
    except FfmpegError:
        reencode_argv = [
            str(ffmpeg),
            "-nostdin",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            str(destination),
        ]
        await _run(reencode_argv, timeout_seconds=timeout_seconds)
    return destination


async def downscale_image(
    source: Path,
    destination: Path,
    *,
    ffmpeg: Path,
    max_edge: int = 768,
    timeout_seconds: float = 60.0,
) -> Path:
    """Write a copy of `source` whose longer edge is at most `max_edge`, never enlarging it.

    Found in the Three Deaths run: 2752x1536 reference images cost a vision model thousands of
    tokens each, and one evaluation request overflowed a 32k context and failed its shot.
    """
    await asyncio.to_thread(destination.parent.mkdir, parents=True, exist_ok=True)
    scale = f"scale='if(gt(iw,ih),min({max_edge},iw),-2)':'if(gt(iw,ih),-2,min({max_edge},ih))'"
    await _run(
        [
            str(ffmpeg),
            "-nostdin",
            "-y",
            "-i",
            str(source),
            "-vf",
            scale,
            "-q:v",
            "3",
            str(destination),
        ],
        timeout_seconds=timeout_seconds,
    )
    return destination
