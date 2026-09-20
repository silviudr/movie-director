"""The shot: the pipeline's unit of rendering, and the home of the caption-safety invariant."""

from __future__ import annotations

import re
import unicodedata
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from movie_director.schemas.caption_safety import assert_caption_safe
from movie_director.schemas.constants import (
    DEFAULT_SHOT_DURATION_SECONDS,
    MAX_SHOT_DURATION_SECONDS,
    MIN_SHOT_DURATION_SECONDS,
)

__all__ = ["DialogueLine", "Shot", "SoundCue"]

_PUNCTUATION = re.compile(r"[^\w\s]", re.UNICODE)

NonEmptyStr = Annotated[str, Field(min_length=1)]


def _normalise_words(text: str) -> tuple[str, ...]:
    """Reduce text to a comparable word tuple: unaccented, lowercased, punctuation stripped."""
    folded = unicodedata.normalize("NFKD", text).casefold()
    return tuple(_PUNCTUATION.sub(" ", folded).split())


def _contains_sequence(haystack: tuple[str, ...], needle: tuple[str, ...]) -> bool:
    """Whole-word contiguous subsequence test.

    Word-level rather than substring so that a one-word line like "No." does not match inside
    an unrelated word such as "nothing".
    """
    if not needle or len(needle) > len(haystack):
        return False
    return any(
        haystack[i : i + len(needle)] == needle for i in range(len(haystack) - len(needle) + 1)
    )


class DialogueLine(BaseModel):
    """One character's spoken line. Never part of a visual prompt."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    character: NonEmptyStr
    text: NonEmptyStr


class SoundCue(BaseModel):
    """One non-speech audio direction, e.g. rain on a window."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    description: NonEmptyStr


class Shot(BaseModel):
    """A single renderable unit.

    `visual_prompt`, `dialogue`, and `sound` are separate fields and are never merged here.
    Composition into a model-ready payload happens at the adapter boundary, so that this type
    stays the place the invariant is guaranteed rather than the place it is undone.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: NonEmptyStr
    index: Annotated[int, Field(ge=0)]
    visual_prompt: NonEmptyStr
    dialogue: tuple[DialogueLine, ...] = ()
    sound: tuple[SoundCue, ...] = ()
    characters: tuple[str, ...] = ()
    duration_seconds: Annotated[
        float, Field(ge=MIN_SHOT_DURATION_SECONDS, le=MAX_SHOT_DURATION_SECONDS)
    ] = DEFAULT_SHOT_DURATION_SECONDS

    @field_validator("visual_prompt")
    @classmethod
    def _visual_prompt_is_caption_safe(cls, value: str) -> str:
        return assert_caption_safe(value, field="visual_prompt")

    @model_validator(mode="after")
    def _dialogue_does_not_leak_into_visual_prompt(self) -> Self:
        """Reject a shot whose visual prompt embeds its own spoken lines.

        This is the literal dialogue-leakage case, and unlike the lexical rules it is exact:
        the words are compared, so differences in casing, punctuation, and spacing do not hide it.
        """
        prompt_words = _normalise_words(self.visual_prompt)
        for line in self.dialogue:
            if _contains_sequence(prompt_words, _normalise_words(line.text)):
                msg = (
                    f"visual_prompt contains the dialogue spoken by {line.character!r} "
                    f"({line.text!r}). Spoken words must appear only in `dialogue`; leaving them "
                    f"in the visual prompt is what causes the model to burn captions into the "
                    f"frame. Describe the delivery instead, e.g. the character's expression or "
                    f"posture as they speak."
                )
                raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _speakers_are_known_characters(self) -> Self:
        unknown = sorted({line.character for line in self.dialogue} - set(self.characters))
        if unknown:
            msg = (
                f"dialogue names {unknown} but `characters` is {list(self.characters)}. Every "
                f"speaker must be listed in `characters` so the asset manager can bind a "
                f"reference image and voice clip to them."
            )
            raise ValueError(msg)
        return self
