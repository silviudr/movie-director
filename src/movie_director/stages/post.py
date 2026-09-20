"""Turning accepted takes into a finished reel.

Run-level, like the Director: it consumes accepted renders and has no `StageState`, exactly as
Phase 3 anticipated.

Normalisation is two-pass and per clip. Measuring then applying is how EBU R128 is meant to work,
and doing it per clip is what makes shot-to-shot levels match -- normalising the finished reel
would leave a quiet shot just as quiet next to a loud one.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from movie_director.adapters.ffmpeg import concat_clips, measure_loudness, normalise_loudness
from movie_director.stages.errors import StageError
from movie_director.storage import RunLayout

__all__ = ["AcceptedClip", "PostProduction"]

AcceptedClip = tuple[int, str, Path]
"""Shot index, shot id, and the clip that was accepted for it."""


class PostProduction:
    """Normalises accepted clips and joins them into the reel."""

    def __init__(
        self,
        layout: RunLayout,
        *,
        ffmpeg: Path,
        target_i: float = -16.0,
        target_tp: float = -1.5,
        target_lra: float = 11.0,
        timeout_seconds: float = 300.0,
    ) -> None:
        self.layout = layout
        self.ffmpeg = ffmpeg
        self.target_i = target_i
        self.target_tp = target_tp
        self.target_lra = target_lra
        self.timeout_seconds = timeout_seconds

    async def assemble(self, clips: Sequence[AcceptedClip]) -> Path:
        """Normalise each clip in shot order, then concatenate into the reel."""
        if not clips:
            msg = (
                "no accepted clips to assemble -- every shot failed. Check the evaluation "
                "sidecars in the run directory for the verdicts that rejected them."
            )
            raise StageError(msg)

        normalised: list[Path] = []
        for index, shot_id, clip in sorted(clips, key=lambda item: item[0]):
            measurement = await measure_loudness(
                clip, ffmpeg=self.ffmpeg, timeout_seconds=self.timeout_seconds
            )
            destination = self.layout.normalised_path(index, shot_id)
            normalised.append(
                await normalise_loudness(
                    clip,
                    destination,
                    ffmpeg=self.ffmpeg,
                    measurement=measurement,
                    target_i=self.target_i,
                    target_tp=self.target_tp,
                    target_lra=self.target_lra,
                    timeout_seconds=self.timeout_seconds,
                )
            )

        return await concat_clips(
            normalised,
            self.layout.reel_path,
            ffmpeg=self.ffmpeg,
            list_path=self.layout.concat_list_path,
            timeout_seconds=self.timeout_seconds,
        )
