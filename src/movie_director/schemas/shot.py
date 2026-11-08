"""The shot: the pipeline's unit of rendering, and the home of the caption-safety invariant."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from movie_director.schemas.caption_safety import INTENDED_TEXT_RULES, assert_caption_safe
from movie_director.schemas.constants import (
    DEFAULT_SHOT_DURATION_SECONDS,
    MAX_SHOT_DURATION_SECONDS,
    MIN_SHOT_DURATION_SECONDS,
)

__all__ = [
    "DialogueLine",
    "Shot",
    "SoundCue",
    "check_intended_text",
    "describe_dialogue_leak",
    "find_dialogue_leak",
]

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


def check_intended_text(value: str) -> str:
    """Reject intended text the prompt cannot carry exactly.

    Angle brackets delimit H3's own markers (`<d>`, `<Picture 1>`), so they are stripped from
    anything placed in the prompt. Intended text containing them would be rendered as something
    other than what the evaluator then demands; refusing it lets the Director rephrase instead.
    """
    if "<" in value or ">" in value:
        msg = f"on_screen_text cannot contain angle brackets: {value!r}"
        raise ValueError(msg)
    return value


class DialogueLine(BaseModel):
    """One character's spoken line. Never part of a visual prompt."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    character: NonEmptyStr
    text: NonEmptyStr
    voice_over: bool = False
    """Heard but not seen: narration by someone not on screen. Needs no reference image, and is
    composed so the video model does not put the words in a visible character's mouth."""


class SoundCue(BaseModel):
    """One non-speech audio direction, e.g. rain on a window."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    description: NonEmptyStr


def find_dialogue_leak(visual_prompt: str, lines: Iterable[DialogueLine]) -> DialogueLine | None:
    """Return the first spoken line whose words appear in `visual_prompt`, if any.

    The literal dialogue-leakage case. Unlike the lexical rules in `caption_safety` this is exact:
    words are compared, so differences in casing, punctuation, and spacing cannot hide a leak.

    Shared deliberately. The Director's wire schema validates identically to `Shot`, and two copies
    of this check would eventually disagree.
    """
    prompt_words = _normalise_words(visual_prompt)
    for line in lines:
        if _contains_sequence(prompt_words, _normalise_words(line.text)):
            return line
    return None


def describe_dialogue_leak(line: DialogueLine) -> str:
    """The rejection message, written so a model can repair its own output."""
    return (
        f"visual_prompt contains the dialogue spoken by {line.character!r} "
        f"({line.text!r}). Spoken words must appear only in `dialogue`; leaving them "
        f"in the visual prompt is what causes the model to burn captions into the "
        f"frame. Describe the delivery instead, e.g. the character's expression or "
        f"posture as they speak."
    )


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
    music: str = ""
    style: str = ""
    on_screen_text: str = ""
    """Text the script explicitly wants the audience to read -- a title card, an epigraph, a sign.
    The only sanctioned route for text into the frame: kept out of `visual_prompt`, rendered
    deliberately, and checked by the evaluator as *intended* text. Empty for almost every shot."""
    """The scene-wide look (stock, colour, aspect, lighting), identical on every shot of a scene."""
    """Non-diegetic score. Empty means none. Kept apart from `sound`, which is diegetic."""
    duration_seconds: Annotated[
        float, Field(ge=MIN_SHOT_DURATION_SECONDS, le=MAX_SHOT_DURATION_SECONDS)
    ] = DEFAULT_SHOT_DURATION_SECONDS

    @model_validator(mode="after")
    def _visual_prompt_is_caption_safe(self) -> Self:
        # Runs after the whole shot is known: intended on-screen text waives the rules about text
        # directives for this shot's description, never the rules about dialogue.
        allow = INTENDED_TEXT_RULES if self.on_screen_text.strip() else frozenset()
        assert_caption_safe(self.visual_prompt, field="visual_prompt", allow=allow)
        return self

    @field_validator("style")
    @classmethod
    def _style_is_caption_safe(cls, value: str) -> str:
        return assert_caption_safe(value, field="style") if value else value

    @field_validator("on_screen_text")
    @classmethod
    def _intended_text_is_renderable(cls, value: str) -> str:
        return check_intended_text(value)

    @field_validator("music")
    @classmethod
    def _music_is_caption_safe(cls, value: str) -> str:
        # Music reaches the same generator prompt, so it may not direct on-screen text either.
        return assert_caption_safe(value, field="music") if value else value

    @model_validator(mode="after")
    def _dialogue_does_not_leak_into_visual_prompt(self) -> Self:
        leak = find_dialogue_leak(self.visual_prompt, self.dialogue)
        if leak is not None:
            raise ValueError(describe_dialogue_leak(leak))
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
