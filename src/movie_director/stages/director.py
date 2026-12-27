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
    check_intended_text,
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
from movie_director.stages.screenplay import (
    extract_dialogue,
    missing_dialogue,
    names_person,
    out_of_order_dialogue,
    repeated_dialogue,
)

__all__ = [
    "Director",
    "DirectorResponse",
    "DraftDialogueLine",
    "DraftShot",
    "DraftSoundCue",
    "split_overfull_shots",
    "strip_eye_light",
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

    @field_validator("on_screen_text")
    @classmethod
    def _intended_text_is_renderable(cls, value: str) -> str:
        return check_intended_text(value)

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
        characters: list[str] = []
        for raw in data.get("characters") or ():
            if isinstance(raw, str):
                name, _ = split_screenplay_name(raw)
                if name and name not in characters:
                    characters.append(name)
        canonical = {name.casefold(): name for name in characters}
        repaired: list[object] = []
        for line in data.get("dialogue") or ():
            fields = (
                line
                if isinstance(line, dict)
                else (line.model_dump() if isinstance(line, DraftDialogueLine) else None)
            )
            if fields is None or not isinstance(fields.get("character"), str):
                repaired.append(line)
                continue
            name, heard_only = split_screenplay_name(fields["character"])
            if not name:
                repaired.append(line)
                continue
            listed = canonical.setdefault(name.casefold(), name)
            if listed == name and name not in characters:
                characters.append(name)
            text = strip_parentheticals(str(fields.get("text", "")))
            if not re.search(r"\w", text):
                # Found planning Episode 1: "Jonathan: ..." for a beat of silence. A line with no
                # words is not dialogue, and H3 would voice the dots as a sound.
                continue
            repaired.append(
                {
                    **fields,
                    "character": listed,
                    "text": text or str(fields.get("text", "")),
                    "voice_over": bool(fields.get("voice_over")) or heard_only,
                }
            )
        cleaned = {**data, "characters": characters, "dialogue": repaired}
        if isinstance(data.get("visual_prompt"), str):
            cleaned["visual_prompt"] = strip_eye_light(data["visual_prompt"])
        if isinstance(data.get("on_screen_text"), str):
            cleaned["on_screen_text"] = strip_wrapping_quotes(data["on_screen_text"])
        return cleaned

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
            if self.shows(name):
                listed.append(name)
                known.add(folded)
        return tuple(listed)

    def shows(self, name: str) -> bool:
        """Whether the visual prompt names this person as someone in the picture."""
        return names_person(self.visual_prompt, name, on_screen_text=self.on_screen_text)

    def as_dialogue_lines(self) -> tuple[DialogueLine, ...]:
        """The lines, with a speaker the picture never names marked as heard off-screen.

        Found in the Three Deaths run: insert shots of folders and of forms being stamped carried
        a line from a character the camera was not on. The speaker was bound as someone to show,
        so every take was rejected for leaving them out -- and the take that did squeeze them in
        was wrong. A speaker the visual prompt does not name is heard, not seen.
        """
        return tuple(
            DialogueLine(
                character=d.character,
                text=d.text,
                voice_over=d.voice_over or not self.shows(d.character),
            )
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
            duration_seconds=fit_duration(
                self.duration_seconds if self.duration_seconds is not None else default_duration,
                words=sum(len(line.text.split()) for line in self.dialogue),
            ),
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
        cast: Sequence[str] = (),
        style: str = "",
    ) -> None:
        if max_reask_attempts < 0:
            msg = f"max_reask_attempts must be >= 0, got {max_reask_attempts}"
            raise ValueError(msg)
        self.client = client
        self.target_duration_seconds = target_duration_seconds
        self.max_reask_attempts = max_reask_attempts
        self.cast = tuple(cast)
        """Characters who exist beyond this script's speakers - those with reference faces."""
        self.style = style.strip()
        """A look fixed by configuration: every shot gets it, whatever the model proposes. Found
        filming two episodes: the Director gave parts of one world different looks (and one
        apartment part a black-and-white look), fixed by hand on every plan."""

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
                    script_text,
                    target_duration_seconds=self.target_duration_seconds,
                    cast=self.cast,
                    style=self.style,
                ),
            ),
        ]

        script_lines = extract_dialogue(script_text)

        def dialogue_is_complete(reply: DirectorResponse) -> str | None:
            spoken = [line.text for shot in reply.shots for line in shot.dialogue]
            missing = missing_dialogue(script_lines, spoken)
            if missing:
                listed = "\n".join(f'  - {speaker}: "{line}"' for speaker, line in missing)
                return (
                    "The breakdown leaves out dialogue that is in the script. Every spoken line "
                    "must appear in the `dialogue` of the shot where it is spoken, attributed to "
                    f"its speaker. Missing:\n{listed}\nKeep the spoken words out of visual_prompt."
                )
            repeated = repeated_dialogue(script_lines, spoken)
            if repeated:
                listed = "\n".join(f'  - "{line}"' for line in repeated)
                return (
                    "The breakdown speaks some lines more often than the script does. Each line "
                    f"belongs to exactly one shot. Spoken again:\n{listed}"
                )
            moved = out_of_order_dialogue(script_lines, spoken)
            if moved:
                listed = "\n".join(f'  - {speaker}: "{line}"' for speaker, line in moved)
                return (
                    "The breakdown puts dialogue in a different order from the script. Lines must "
                    "be spoken in script order, because each one answers the one before it. Moved "
                    f"earlier than the script places them:\n{listed}"
                )
            return None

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
        known = {name.casefold() for name in cast}
        cast += [name for name in self.cast if name.casefold() not in known]
        shots = tuple(
            draft.to_shot(
                shot_id=f"{scene_id}-shot-{index:03d}",
                index=index,
                default_duration=self.target_duration_seconds,
                style=self.style or response.style,
                cast=cast,
            )
            for index, draft in enumerate(response.shots)
        )
        shots = split_overfull_shots(
            shots, scene_id=scene_id, default_duration=self.target_duration_seconds
        )
        return Scene(id=scene_id, title=response.title, source_text=source_text, shots=shots)


_SCREENPLAY_MARKER = re.compile(r"\s*\((?P<mark>[^)]*)\)\s*$")
_HEARD_ONLY = {"V.O.", "VO", "V/O", "O.S.", "OS", "O.C.", "OC", "VOICE-OVER", "VOICEOVER"}
_PARENTHETICAL = re.compile(r"\([^)]*\)")


def split_screenplay_name(raw: str) -> tuple[str, bool]:
    """`CAEL (V.O.)` -> (`CAEL`, True). Screenplay extensions are not part of a name.

    Found in the Three Deaths test: the Director copied `(V.O.)` into the speaker's name and left
    `voice_over` off, so the asset manager looked for a folder named `cael-v-o` and demanded a face.
    """
    name, heard_only = raw.strip(), False
    while (match := _SCREENPLAY_MARKER.search(name)) is not None:
        mark = match.group("mark").strip().upper().replace(" ", "")
        if mark.replace("'", "") in {"CONTD", "CONT", "CONTINUED"} or mark in _HEARD_ONLY:
            heard_only = heard_only or mark in _HEARD_ONLY
            name = name[: match.start()].strip()
        else:
            break
    return name, heard_only


def strip_parentheticals(text: str) -> str:
    """Remove delivery notes like `(softening slightly)` -- they are directions, not words to say.

    Found in the Three Deaths test: six lines carried screenplay parentheticals inside the dialogue
    text, which the video model would have spoken aloud.
    """
    return " ".join(_PARENTHETICAL.sub(" ", text).split())


_SENTENCE = re.compile(r"[^.!?]+[.!?]*")
_EYES = re.compile(r"\b(eyes?|pupils?|iris(es)?)\b", re.IGNORECASE)
_LIT = re.compile(
    r"\b(glow\w*|lights? up|lit up|reflect(s|ing|ed)?|amber|gleam\w*|shin\w*|highlight\w*"
    r"|sparkl\w*)\b",
    re.IGNORECASE,
)


def strip_eye_light(text: str) -> str:
    """Drop sentences that put light in someone's eyes.

    Found watching Episode 1: "the amber light reflects in her pupils" and "her eyes light up with
    determination" are figures of speech to a reader and literal instructions to H3, which gave
    Deea glowing eyes. Such a sentence adds nothing a viewer would miss, so it is removed, not
    reworded. If every sentence would go, the text is left as it was.
    """
    sentences = _SENTENCE.findall(text)
    kept = [x for x in sentences if not (_EYES.search(x) and _LIT.search(x))]
    if not kept or len(kept) == len(sentences):
        return text
    return " ".join(x.strip() for x in kept)


def strip_wrapping_quotes(text: str) -> str:
    """Drop wrapping quotes: around a title or epigraph they are punctuation, not text to render."""
    stripped = text.strip()
    pairs = {'"': '"', "'": "'", "\u201c": "\u201d"}
    while len(stripped) >= 2 and pairs.get(stripped[0]) == stripped[-1]:
        stripped = stripped[1:-1].strip()
    return stripped


SPEECH_WORDS_PER_SECOND = 2.5
"""Unhurried screen delivery. Used only to make sure a shot is long enough for its lines."""

MAX_RENDER_SECONDS = 15.0
"""The longest shot MiniMax-H3 was trained on (~362 frames at 24 fps)."""


def fit_duration(planned: float, *, words: int) -> float:
    """Lengthen a shot whose dialogue cannot be spoken in it, up to what the model can render.

    Found in the Three Deaths test: the Director gave every shot the 8 s target, while Claude's
    longer speeches need 12-14 s at a natural pace and would have been rushed or cut off.
    """
    needed = words / SPEECH_WORDS_PER_SECOND + 1.0 if words else 0.0
    return min(max(planned, needed), max(planned, MAX_RENDER_SECONDS))


_WORDS_PER_TAKE = int((MAX_RENDER_SECONDS - 1.0) * SPEECH_WORDS_PER_SECOND)
_CONTINUED = "Continuing the same moment, from a slightly different angle: "


def split_overfull_shots(
    shots: Sequence[Shot], *, scene_id: str, default_duration: float
) -> tuple[Shot, ...]:
    """Repair, don't reject: give dialogue that cannot be spoken in one take more takes.

    Found planning Episode 1: the Director packed five lines, about seventy words, into one
    15-second shot -- nearly thirty seconds of speech that H3 would have rushed or cut. Lines are
    packed, in order, into consecutive shots of at most one take's worth of words; a single line
    longer than that keeps a shot of its own. Shots are renumbered afterwards.
    """
    out: list[Shot] = []
    for shot in shots:
        chunks: list[list[DialogueLine]] = []
        count = 0
        for line in shot.dialogue:
            words = len(line.text.split())
            if chunks and count + words <= _WORDS_PER_TAKE:
                chunks[-1].append(line)
                count += words
            else:
                chunks.append([line])
                count = words
        if len(chunks) <= 1:
            out.append(shot)
            continue
        heard_only = {d.character for d in shot.dialogue} - {
            d.character for d in shot.dialogue if not d.voice_over
        }
        for part, lines in enumerate(chunks):
            words = sum(len(line.text.split()) for line in lines)
            speakers = {line.character for line in lines}
            # An off-screen speaker belongs only to the takes they speak in: left in another
            # take's cast, they become a silent visible person whose face is demanded.
            cast = tuple(c for c in shot.characters if c not in heard_only or c in speakers)
            out.append(
                shot.model_copy(
                    update={
                        "visual_prompt": shot.visual_prompt
                        if part == 0
                        else _CONTINUED + shot.visual_prompt,
                        "dialogue": tuple(lines),
                        "characters": cast,
                        # Kept on every take: the description still shows the card.
                        "on_screen_text": shot.on_screen_text,
                        "duration_seconds": fit_duration(default_duration, words=words),
                    }
                )
            )
    return tuple(
        shot.model_copy(update={"index": index, "id": f"{scene_id}-shot-{index:03d}"})
        for index, shot in enumerate(out)
    )
