"""Reading the dialogue out of a screenplay, to check the Director did not drop any.

Found on real hardware in Phase 11: about one reply in seven from a real model was schema-valid
but silently omitted the script's only spoken line. No validator on the reply alone can catch that
-- an empty dialogue list is legal -- but the source can. Screenplay format marks dialogue
unambiguously: a character cue in capitals on its own line, then the lines until a blank one.

Scripts not written in screenplay format yield nothing, so they are simply not checked.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

__all__ = [
    "ScriptLine",
    "extract_dialogue",
    "missing_dialogue",
    "names_person",
    "out_of_order_dialogue",
    "repeated_dialogue",
]

ScriptLine = tuple[str, str]
"""Speaker and what they say."""

_CUE = re.compile(
    r"^(?P<name>[A-Z][A-Z0-9 .'\-]{0,40}?)\s*(?:\((?:V\.O\.|O\.S\.|O\.C\.|CONT'D)\))?$"
)
_NOT_A_CUE = ("INT.", "EXT.", "INT/EXT", "I/E", "FADE", "CUT TO", "DISSOLVE", "SMASH")
_WORD = re.compile(r"[a-z0-9']+")
_QUOTED = re.compile(r"\"[^\"]*\"|\u201c[^\u201d]*\u201d|(?<!\w)'[^'\n]*'(?!\w)")


def names_person(visual_prompt: str, name: str, *, on_screen_text: str = "") -> bool:
    """Whether a visual prompt names this person as someone in the picture.

    Whole words only, so "Ann" is not found in "banner". A name inside quotes, or inside the
    shot's own on-screen text, is wording, not a person: the Three Deaths title card "THREE
    DEATHS, ONE JONATHAN, AND ONE PIE" bound Jonathan's face. The on-screen text is removed only
    where it appears with its exact capitalisation, so on-screen "JONATHAN" does not hide
    "Jonathan holds up his badge".
    """
    described = visual_prompt
    text = on_screen_text.strip()
    if text:
        described = described.replace(text, " ")
    described = _QUOTED.sub(" ", described).casefold()
    return re.search(rf"\b{re.escape(name.casefold())}\b", described) is not None


def extract_dialogue(script: str) -> list[ScriptLine]:
    """Every (speaker, line) in a screenplay-formatted script, in order."""
    found: list[ScriptLine] = []
    lines = script.splitlines()
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        match = _CUE.match(stripped)
        is_cue = (
            match is not None
            and not stripped.endswith(":")
            and not stripped.startswith(_NOT_A_CUE)
            and any(ch.isalpha() for ch in stripped)
        )
        if not is_cue or match is None:
            index += 1
            continue
        spoken: list[str] = []
        index += 1
        while index < len(lines) and lines[index].strip():
            text = lines[index].strip()
            if not (text.startswith("(") and text.endswith(")")):  # skip parentheticals
                spoken.append(text)
            index += 1
        if spoken:
            found.append((match.group("name").strip(), " ".join(spoken)))
    return found


def _words(text: str) -> list[str]:
    return _WORD.findall(text.casefold())


def missing_dialogue(
    script_lines: Iterable[ScriptLine], spoken: Iterable[str], *, coverage: float = 0.6
) -> list[ScriptLine]:
    """Script lines whose words are mostly absent from what the breakdown has characters say.

    Deliberately lenient: a model may split a line across shots or tidy its punctuation, and that
    is fine. Only a line that has substantially disappeared counts as missing.
    """
    heard = set()
    for text in spoken:
        heard.update(_words(text))
    missing: list[ScriptLine] = []
    for speaker, line in script_lines:
        words = _words(line)
        if words and sum(w in heard for w in words) / len(words) < coverage:
            missing.append((speaker, line))
    return missing


_FRAGMENTS = 4


def out_of_order_dialogue(
    script_lines: Iterable[ScriptLine], spoken: Iterable[str]
) -> list[ScriptLine]:
    """Script lines the breakdown speaks *before* a line that precedes them in the script.

    Found in the Three Deaths test: the Director moved Jonathan's compliment two shots earlier,
    so Claude's reply no longer followed it. Each script line is looked for from where the
    previous one was found onward; only a line found nowhere after that, but somewhere before, is
    out of order.

    Searching from the start instead rejected every plan of Episode 1: Deea says "I know." twice,
    and short lines like "What?" share their words with many others, so the second "I know." was
    always located at the first one.
    """
    heard = [set(_words(text)) for text in spoken]
    moved: list[ScriptLine] = []
    latest = 0
    for speaker, line in script_lines:
        words = set(_words(line))
        if not words:
            continue

        def covered(start: int, words: set[str] = words) -> int | None:
            """Where a line starting at `start` is covered, counting up to four consecutive
            fragments: a Director may split one line across shots."""
            seen: set[str] = set()
            for end in range(start, min(start + _FRAGMENTS, len(heard))):
                seen |= heard[end] & words
                if len(seen) * 2 >= len(words):
                    return end
            return None

        position = next(
            (end for i in range(latest, len(heard)) if (end := covered(i)) is not None), None
        )
        if position is not None:
            latest = position
        elif any(covered(i) is not None for i in range(latest)):
            moved.append((speaker, line))
    return moved


def repeated_dialogue(script_lines: Iterable[ScriptLine], spoken: Iterable[str]) -> list[str]:
    """Spoken lines the breakdown says more often than the script does.

    Found planning Episode 1: the Director spoke two of Jonathan's voice-over lines in one shot
    and again, word for word, in a later one. A line the script itself repeats ("I know.") may be
    spoken as often as the script says it.
    """
    allowed: dict[tuple[str, ...], int] = {}
    for _, line in script_lines:
        key = tuple(_words(line))
        allowed[key] = allowed.get(key, 0) + 1
    said: dict[tuple[str, ...], int] = {}
    repeated: list[str] = []
    for text in spoken:
        key = tuple(_words(text))
        if not key:
            continue
        said[key] = said.get(key, 0) + 1
        if key in allowed and said[key] == allowed[key] + 1:
            repeated.append(text)
    return repeated
