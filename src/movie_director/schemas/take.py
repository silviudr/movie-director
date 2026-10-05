"""Provenance records: what was sent to a generator, and what came back.

Principle 4 of `specs/mission.md` says every artefact must be reproducible. `Take` is where that
is made true or broken: if a field needed to regenerate a clip is absent here, it is absent
everywhere.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from movie_director.schemas.caption_safety import INTENDED_TEXT_RULES, assert_caption_safe

__all__ = ["RenderResult", "Take"]


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Take(BaseModel):
    """One render attempt for one shot, with everything needed to reproduce it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shot_id: Annotated[str, Field(min_length=1)]
    attempt: Annotated[int, Field(ge=1)]
    seed: Annotated[int, Field(ge=0)]
    model_id: Annotated[str, Field(min_length=1)]

    resolved_visual_prompt: Annotated[str, Field(min_length=1)]
    """The visual prompt exactly as sent. Caption-checked, like the shot it came from."""

    on_screen_text: str = ""
    """Intended text the shot was asked to render, if any -- recorded so a take with a title card
    can be told apart from one that hallucinated text."""

    negative_prompt: str = ""
    """Suppression cues sent alongside the prompt.

    Deliberately NOT caption-checked. A negative prompt's whole job is to name the things that
    must not appear -- "no subtitles, no captions, no on-screen text" -- so every lexical rule in
    `caption_safety` would fire on a correct value. Keeping it a separate field is what lets the
    rules stay strict on `resolved_visual_prompt`, where a match really is a defect. Concatenating
    the two would make the invariant unenforceable at precisely the point it matters most.
    """

    asset_digests: dict[str, str] = Field(default_factory=dict)
    """Role -> content digest for every input asset, so a rerun can prove it used the same files."""

    created_at: datetime = Field(default_factory=_utcnow)

    @model_validator(mode="after")
    def _prompt_is_caption_safe(self) -> Self:
        # Same waiver as the Shot it came from. Found in the Three Deaths run: this record kept
        # the strict rule, so every title card failed here, before the generator was even called.
        allow = INTENDED_TEXT_RULES if self.on_screen_text.strip() else frozenset()
        assert_caption_safe(
            self.resolved_visual_prompt, field="resolved_visual_prompt", allow=allow
        )
        return self


class RenderResult(BaseModel):
    """The artefact a take produced."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    take: Take
    video_path: Path
    duration_seconds: Annotated[float, Field(gt=0)]
    has_audio: bool
