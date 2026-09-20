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

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from movie_director.adapters.errors import SchemaValidationError
from movie_director.adapters.messages import Message
from movie_director.adapters.protocols import ChatClient
from movie_director.schemas.caption_safety import assert_caption_safe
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
    duration_seconds: (
        Annotated[float, Field(ge=MIN_SHOT_DURATION_SECONDS, le=MAX_SHOT_DURATION_SECONDS)] | None
    ) = None

    @field_validator("visual_prompt")
    @classmethod
    def _visual_prompt_is_caption_safe(cls, value: str) -> str:
        return assert_caption_safe(value, field="visual_prompt")

    @model_validator(mode="after")
    def _dialogue_does_not_leak_into_visual_prompt(self) -> Self:
        leak = find_dialogue_leak(self.visual_prompt, self.as_dialogue_lines())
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

    def as_dialogue_lines(self) -> tuple[DialogueLine, ...]:
        return tuple(DialogueLine(character=d.character, text=d.text) for d in self.dialogue)

    def to_shot(self, *, shot_id: str, index: int, default_duration: float) -> Shot:
        return Shot(
            id=shot_id,
            index=index,
            visual_prompt=self.visual_prompt,
            dialogue=self.as_dialogue_lines(),
            sound=tuple(SoundCue(description=s.description) for s in self.sound),
            characters=self.characters,
            duration_seconds=self.duration_seconds
            if self.duration_seconds is not None
            else default_duration,
        )


class DirectorResponse(BaseModel):
    """The whole breakdown, as the model returns it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: NonEmptyStr
    shots: Annotated[tuple[DraftShot, ...], Field(min_length=1)]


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

        last_feedback = ""
        for attempt in range(1, self.max_reask_attempts + 2):
            try:
                response = await self.client.complete_structured(messages, DirectorResponse)
            except SchemaValidationError as exc:
                last_feedback = exc.feedback
                if attempt > self.max_reask_attempts:
                    raise DirectorError(attempt, last_feedback) from exc
                messages = [
                    *messages,
                    Message(role="assistant", content=exc.raw_content),
                    Message(role="user", content=reask_prompt(exc.feedback)),
                ]
                continue
            return self._assemble(response, scene_id=scene_id, source_text=script_text)

        raise DirectorError(self.max_reask_attempts + 1, last_feedback)

    def _assemble(self, response: DirectorResponse, *, scene_id: str, source_text: str) -> Scene:
        """Attach the identity the model was deliberately not asked to invent."""
        shots = tuple(
            draft.to_shot(
                shot_id=f"{scene_id}-shot-{index:03d}",
                index=index,
                default_duration=self.target_duration_seconds,
            )
            for index, draft in enumerate(response.shots)
        )
        return Scene(id=scene_id, title=response.title, source_text=source_text, shots=shots)
