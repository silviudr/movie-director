"""Composing MiniMax-H3's sectioned prompt from a generator job.

H3 does not take separate visual, dialogue and sound inputs. It takes one string with three named
sections, and dialogue lives *inline* in the first, marked with a speaker tag and delimiters:

    integrated_multimodal_description: [Shot 1] <picture> ... Marlowe speaks (S1):
        <d>[English] You never called me back.</d> ... No subtitles, captions ... in the frame.
    overall_soundscape: <diegetic sound>
    non_diegetic_music: <score, or None.>

This is where Principle 2's separation is finally merged -- at the adapter boundary, as designed.
Being able to wrap each line in `<d>` markers depends entirely on knowing which text is dialogue,
which is only possible because nothing upstream ever merged it into prose.

Names mean nothing to H3. It sees its references labelled `<Picture 1>`, `<Picture 2>`, ... and
`<Audio 1>`, ... in the order they are sent, and the prompt has to use those labels to say which
face is which character. Found in the Three Deaths run: "JONATHAN speaks" with two faces bound
gave Jonathan's line to Claude, and a two-shot with one face bound showed that face twice.
"""

from __future__ import annotations

import re
from typing import Final

from movie_director.adapters.generator import GeneratorJob, voice_references

__all__ = [
    "MAX_REF_AUDIOS",
    "MAX_REF_IMAGES",
    "compose_h3_prompt",
    "picture_labels",
    "sanitise_dialogue",
    "speaker_tags",
]

MAX_REF_IMAGES: Final = 9
MAX_REF_AUDIOS: Final = 3
_COUNTS: Final = {1: "one person", 2: "two people", 3: "three people", 4: "four people"}

_MARKER_CHARS = str.maketrans({"<": "", ">": ""})


def sanitise_dialogue(text: str) -> str:
    """Strip angle brackets so a line can never close its own `<d>` marker early."""
    return " ".join(text.translate(_MARKER_CHARS).split())


def speaker_tags(job: GeneratorJob) -> dict[str, str]:
    """`S1`, `S2`, ... per distinct speaker, in order of first line -- stable for a given shot."""
    tags: dict[str, str] = {}
    for line in job.dialogue:
        tags.setdefault(line.character, f"S{len(tags) + 1}")
    return tags


def picture_labels(job: GeneratorJob) -> tuple[dict[str, list[str]], list[str]]:
    """`<Picture n>` labels per character, in order of first picture, and those of the setting.

    Only references the model actually receives are labelled.
    """
    people: dict[str, list[str]] = {owner: [] for owner in job.reference_owners if owner}
    setting: list[str] = []
    for number, owner in enumerate(job.reference_owners[:MAX_REF_IMAGES], start=1):
        label = f"<Picture {number}>"
        if owner:
            people[owner].append(label)
        else:
            setting.append(label)
    return people, setting


def _join(labels: list[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + f" and {labels[-1]}"


_REFLECTION = re.compile(r"\b(mirror|reflection|reflected)", re.IGNORECASE)


def _casting(
    people: dict[str, list[str]], setting: list[str], *, reflections: bool = False
) -> list[str]:
    """Who each face is, how many people the frame holds, and where it is.

    A mirror shot shows its person twice on purpose, so the count says reflections are exempt
    rather than telling the model to avoid the very image the shot is about.
    """
    sentences = [
        f"{name} is the person shown in {_join(labels)}."
        for name, labels in people.items()
        if labels
    ]
    if people:
        names = list(people)
        count = _COUNTS.get(len(names), f"{len(names)} people")
        who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" and {names[-1]}"
        once = (
            "each appearing once in person; reflections do not count"
            if reflections
            else ("each appearing once")
        )
        sentences.append(f"The frame holds exactly {count}: {who}, {once}.")
    if setting:
        sentences.append(f"The setting is the place shown in {_join(setting)}.")
    return sentences


def _suppression_sentence(negative_prompt: str) -> str:
    """The turbo sampler has no negative input, so suppression is stated in the positive prompt."""
    terms = ", ".join(t.strip() for t in negative_prompt.split(",") if t.strip())
    return f"No {terms} anywhere in the frame." if terms else ""


def compose_h3_prompt(job: GeneratorJob, *, language: str = "English", shot_number: int = 1) -> str:
    """Render a job as H3's three-section prompt."""
    tags = speaker_tags(job)
    people, setting = picture_labels(job)
    audio = {
        character: f"<Audio {number}>"
        for number, (character, _) in enumerate(voice_references(job)[:MAX_REF_AUDIOS], start=1)
    }
    # The scene-wide style leads every shot, so consecutive shots share a look (Phase 11 found
    # letterboxing and colour grade drifting between shots when nothing carried it).
    lead = f"{job.style.strip().rstrip('.')}. " if job.style.strip() else ""
    casting = _casting(people, setting, reflections=bool(_REFLECTION.search(job.visual_prompt)))
    opening = " ".join([*casting, job.visual_prompt.strip().rstrip(".") + "."])
    description = [f"[Shot {shot_number}] {lead}{opening}"]
    for line in job.dialogue:
        text = sanitise_dialogue(line.text)
        tag = tags[line.character]
        voice = f", in the voice from {audio[line.character]}" if line.character in audio else ""
        if line.voice_over:
            # Heard, not seen: say so, or the model animates a visible mouth to match.
            description.append(
                f"An off-screen voice{voice} ({tag}), spoken by no one in the frame, says: "
                f"<d>[{language}] {text}</d>"
            )
        elif people.get(line.character):
            face = _join(people[line.character])
            description.append(
                f"{line.character}, the person from {face}{voice} ({tag}), says: "
                f"<d>[{language}] {text}</d>"
            )
        else:
            description.append(f"{line.character}{voice} ({tag}) says: <d>[{language}] {text}</d>")
    listeners = [name for name, labels in people.items() if labels]
    if listeners and any(line.voice_over for line in job.dialogue):
        # Found watching Episode 1: with Cael heard off-screen and only Deea in the frame, H3
        # moved Deea's lips to his voice. "Spoken by no one in the frame" was not enough; saying
        # what the visible people do instead is.
        who = (
            listeners[0]
            if len(listeners) == 1
            else ", ".join(listeners[:-1]) + (f" and {listeners[-1]}")
        )
        if all(line.voice_over for line in job.dialogue):
            description.append(
                f"{who} only listen{'s' if len(listeners) == 1 else ''} in silence, lips closed, "
                "while the off-screen voice speaks."
            )
        else:
            description.append(
                f"While the off-screen voice speaks, {who} keep{'s' if len(listeners) == 1 else ''}"
                " lips closed; on screen, each person speaks only their own lines."
            )
    intended = job.on_screen_text.strip()
    if intended:
        # H3 renders text it finds written verbatim in the prompt; that is the intended use here.
        exact = sanitise_dialogue(intended)
        description.append(
            f'The frame shows this exact text, crisp and correctly spelled: "{exact}".'
        )
    suppression = _suppression_sentence(job.negative_prompt)
    if suppression:
        description.append(
            f"Apart from that text, {suppression[0].lower()}{suppression[1:]}"
            if intended
            else suppression
        )

    soundscape = [cue.description.strip().rstrip(".") + "." for cue in job.sound]
    if tags:
        voices = "one voice" if len(tags) == 1 else f"{len(tags)} distinct voices"
        soundscape.append(f"Clear foreground speech from {voices}.")
    soundscape.append("No narrator, no extra words.")

    music = job.music.strip() or "None."

    return (
        f"integrated_multimodal_description: {' '.join(description)}\n"
        f"overall_soundscape: {' '.join(soundscape)}\n"
        f"non_diegetic_music: {music}"
    )
