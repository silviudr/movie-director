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
"""

from __future__ import annotations

from movie_director.adapters.generator import GeneratorJob

__all__ = ["compose_h3_prompt", "sanitise_dialogue", "speaker_tags"]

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


def _suppression_sentence(negative_prompt: str) -> str:
    """The turbo sampler has no negative input, so suppression is stated in the positive prompt."""
    terms = ", ".join(t.strip() for t in negative_prompt.split(",") if t.strip())
    return f"No {terms} anywhere in the frame." if terms else ""


def compose_h3_prompt(job: GeneratorJob, *, language: str = "English", shot_number: int = 1) -> str:
    """Render a job as H3's three-section prompt."""
    tags = speaker_tags(job)
    # The scene-wide style leads every shot, so consecutive shots share a look (Phase 11 found
    # letterboxing and colour grade drifting between shots when nothing carried it).
    lead = f"{job.style.strip().rstrip('.')}. " if job.style.strip() else ""
    description = [f"[Shot {shot_number}] {lead}{job.visual_prompt.strip().rstrip('.')}."]
    for line in job.dialogue:
        text = sanitise_dialogue(line.text)
        tag = tags[line.character]
        if line.voice_over:
            # Heard, not seen: say so, or the model animates a visible mouth to match.
            description.append(
                f"An off-screen voice-over ({tag}), spoken by no one in the frame: "
                f"<d>[{language}] {text}</d>"
            )
        else:
            description.append(f"{line.character} speaks ({tag}): <d>[{language}] {text}</d>")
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
