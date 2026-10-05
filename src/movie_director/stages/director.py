"""The Director: raw script text into a validated Scene.

Run-level, not per-shot. Phase 3's `StageState` describes one shot's journey; the Director produces
the shots that journey is made of, so it implements no `Stage` protocol and occupies no state.

The model is asked for a *wire* schema rather than the domain model. Making a language model invent
stable ids and keep a contiguous index sequence is asking it to do bookkeeping it is bad at, when
the caller can do it perfectly. The wire schema nevertheless validates identically to `Shot`, which
is what makes a caption-safety failure surface during adapter validation -- complete with the
feedback the re-ask loop sends back.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from movie_director.adapters.messages import Message
from movie_director.adapters.protocols import ChatClient
from movie_director.schemas.caption_safety import INTENDED_TEXT_RULES, assert_caption_safe
from movie_director.schemas.constants import (
    DEFAULT_SHOT_DURATION_SECONDS,
    MAX_SHOT_DURATION_SECONDS,
    MIN_SHOT_DURATION_SECONDS,
)
from movie_director.schemas.scene import Scene
from movie_director.schemas.shot import (
    DialogueLine,
    Shot,
    SoundCue,
    describe_dialogue_leak,
    find_dialogue_leak,
)
from movie_director.stages.errors import DirectorError
from movie_director.stages.prompts import (
    DIRECTOR_SYSTEM_PROMPT,
    director_user_prompt,
    reask_prompt,
)
from movie_director.stages.reask import ask_with_reask
from movie_director.stages.screenplay import extract_dialogue, missing_dialogue

__all__ = [
    "Director",
    "DirectorResponse",
    "DraftDialogueLine",
    "DraftShot",
    "DraftSoundCue",
]

NonEmptyStr = Annotated[str, Field(min_length=1)]


class DraftDialogueLine(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    character: NonEmptyStr
    text: NonEmptyStr
    voice_over: bool = False


class DraftSoundCue(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    description: NonEmptyStr


class DraftShot(BaseModel):
    """One shot as the model returns it: no id, no index, same invariants as `Shot`.

    The caption-safety checks here are not a second implementation -- they call the same functions
    `Shot` does. Two copies of this rule would eventually disagree, and the one that mattered would
    be whichever was weaker.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    visual_prompt: NonEmptyStr
    dialogue: tuple[DraftDialogueLine, ...] = ()
    sound: tuple[DraftSoundCue, ...] = ()
    characters: tuple[str, ...] = ()
    music: str = ""
    on_screen_text: str = ""
    duration_seconds: (
        Annotated[float, Field(ge=MIN_SHOT_DURATION_SECONDS, le=MAX_SHOT_DURATION_SECONDS)] | None
    ) = None

    @model_validator(mode="after")
    def _visual_prompt_is_caption_safe(self) -> Self:
        allow = INTENDED_TEXT_RULES if self.on_screen_text.strip() else frozenset()
        assert_caption_safe(self.visual_prompt, field="visual_prompt", allow=allow)
        return self

    @field_validator("music")
    @classmethod
    def _music_is_caption_safe(cls, value: str) -> str:
        return assert_caption_safe(value, field="music") if value else value

    @model_validator(mode="after")
    def _dialogue_does_not_leak_into_visual_prompt(self) -> Self:
        leak = find_dialogue_leak(self.visual_prompt, self.as_dialogue_lines())
        if leak is not None:
            raise ValueError(describe_dialogue_leak(leak))
        return self

    @model_validator(mode="before")
    @classmethod
    def _list_every_speaker(cls, data: object) -> object:
        """Repair, don't reject: make sure every speaker appears in `characters`.

        Found on real hardware in Phase 11. A real model repeatedly wrote a line of dialogue while
        leaving its speaker out of `characters`, exhausting the re-ask budget -- and in one run it
        satisfied the validator by *deleting the dialogue*. Keeping the two lists consistent is
        bookkeeping the caller does perfectly and a model does badly, the same reason Phase 6
        stopped asking for ids and indices. Names are matched case-insensitively, so a screenplay's
        `MARLOWE` resolves to the listed `Marlowe` rather than becoming a second character.

        The domain `Shot` keeps its strict check; this only guarantees assembly can satisfy it.
        """
        if not isinstance(data, dict):
            return data
        characters = [c for c in data.get("characters") or () if isinstance(c, str)]
        canonical = {name.casefold(): name for name in characters}
        repaired: list[object] = []
        for line in data.get("dialogue") or ():
            name = (
                line.get("character")
                if isinstance(line, dict)
                else getattr(line, "character", None)
            )
            if not isinstance(name, str) or not name.strip():
                repaired.append(line)
                continue
            listed = canonical.setdefault(name.casefold(), name)
            if listed == name and name not in characters:
                characters.append(name)
            if isinstance(line, dict):
                repaired.append({**line, "character": listed})
            elif isinstance(line, DraftDialogueLine):
                repaired.append(line.model_copy(update={"character": listed}))
            else:
                repaired.append(line)
        return {**data, "characters": characters, "dialogue": repaired}

    def visible_characters(self, cast: Sequence[str]) -> tuple[str, ...]:
        """`characters`, plus any cast member the visual prompt names.

        Found in Phase 11: a real model filled `characters` only for speakers, so a shot showing
        Marlowe silently had no references bound and the video model invented a different face.
        The cast comes from the script, so the caller can derive this instead of trusting it.
        """
        listed = list(self.characters)
        known = {name.casefold() for name in listed}
        for name in cast:
            folded = name.casefold()
            if folded in known:
                continue
            if re.search(rf"\b{re.escape(folded)}\b", self.visual_prompt.casefold()):
                listed.append(name)
                known.add(folded)
        return tuple(listed)

    def as_dialogue_lines(self) -> tuple[DialogueLine, ...]:
        return tuple(
            DialogueLine(character=d.character, text=d.text, voice_over=d.voice_over)
            for d in self.dialogue
        )

    def to_shot(
        self,
        *,
        shot_id: str,
        index: int,
        default_duration: float,
        style: str = "",
        cast: Sequence[str] = (),
    ) -> Shot:
        return Shot(
            id=shot_id,
            index=index,
            visual_prompt=self.visual_prompt,
            dialogue=self.as_dialogue_lines(),
            sound=tuple(SoundCue(description=s.description) for s in self.sound),
            characters=self.visible_characters(cast),
            music=self.music,
            style=style,
            on_screen_text=self.on_screen_text,
            duration_seconds=self.duration_seconds
            if self.duration_seconds is not None
            else default_duration,
        )


class DirectorResponse(BaseModel):
    """The whole breakdown, as the model returns it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: NonEmptyStr
    style: str = ""
    """Decided once, before any shot -- it precedes `shots` in the schema on purpose."""

    shots: Annotated[tuple[DraftShot, ...], Field(min_length=1)]

    @field_validator("style")
    @classmethod
    def _style_is_caption_safe(cls, value: str) -> str:
        return assert_caption_safe(value, field="style") if value else value


class Director:
    """Turns script text into a `Scene`, re-asking a bounded number of times if rejected."""

    def __init__(
        self,
        client: ChatClient,
        *,
        target_duration_seconds: float = DEFAULT_SHOT_DURATION_SECONDS,
        max_reask_attempts: int = 2,
    ) -> None:
        if max_reask_attempts < 0:
            msg = f"max_reask_attempts must be >= 0, got {max_reask_attempts}"
            raise ValueError(msg)
        self.client = client
        self.target_duration_seconds = target_duration_seconds
        self.max_reask_attempts = max_reask_attempts

    async def direct(self, script_text: str, *, scene_id: str) -> Scene:
        """Break `script_text` into shots.

        A rejected reply is re-asked with the validation feedback attached, so the model sees
        what it got wrong. Transport failures are not re-asked: they propagate untouched,
        because a dead endpoint is not a misunderstanding.
        """
        messages = [
            Message(role="system", content=DIRECTOR_SYSTEM_PROMPT),
            Message(
                role="user",
                content=director_user_prompt(
                    script_text, target_duration_seconds=self.target_duration_seconds
                ),
            ),
        ]

        script_lines = extract_dialogue(script_text)

        def dialogue_is_complete(reply: DirectorResponse) -> str | None:
            spoken = [line.text for shot in reply.shots for line in shot.dialogue]
            missing = missing_dialogue(script_lines, spoken)
            if not missing:
                return None
            listed = "\n".join(f'  - {speaker}: "{line}"' for speaker, line in missing)
            return (
                "The breakdown leaves out dialogue that is in the script. Every spoken line must "
                "appear in the `dialogue` of the shot where it is spoken, attributed to its "
                f"speaker. Missing:\n{listed}\nKeep the spoken words out of visual_prompt."
            )

        response = await ask_with_reask(
            self.client,
            messages,
            DirectorResponse,
            max_reask_attempts=self.max_reask_attempts,
            build_reask=reask_prompt,
            on_exhausted=DirectorError,
            check=dialogue_is_complete if script_lines else None,
        )
        return self._assemble(response, scene_id=scene_id, source_text=script_text)

    def _assemble(self, response: DirectorResponse, *, scene_id: str, source_text: str) -> Scene:
        """Attach the identity the model was deliberately not asked to invent."""
        cast = list(dict.fromkeys(speaker for speaker, _ in extract_dialogue(source_text)))
        shots = tuple(
            draft.to_shot(
                shot_id=f"{scene_id}-shot-{index:03d}",
                index=index,
                default_duration=self.target_duration_seconds,
                style=response.style,
                cast=cast,
            )
            for index, draft in enumerate(response.shots)
        )
        return Scene(id=scene_id, title=response.title, source_text=source_text, shots=shots)
