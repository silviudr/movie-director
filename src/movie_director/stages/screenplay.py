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

__all__ = ["ScriptLine", "extract_dialogue", "missing_dialogue", "out_of_order_dialogue"]

ScriptLine = tuple[str, str]
"""Speaker and what they say."""

_CUE = re.compile(
    r"^(?P<name>[A-Z][A-Z0-9 .'\-]{0,40}?)\s*(?:\((?:V\.O\.|O\.S\.|O\.C\.|CONT'D)\))?$"
)
_NOT_A_CUE = ("INT.", "EXT.", "INT/EXT", "I/E", "FADE", "CUT TO", "DISSOLVE", "SMASH")
_WORD = re.compile(r"[a-z0-9']+")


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

        def matches(i: int, words: set[str] = words) -> bool:
            return len(words & heard[i]) * 2 >= len(words)

        position = next((i for i in range(latest, len(heard)) if matches(i)), None)
        if position is not None:
            latest = position
        elif any(matches(i) for i in range(latest)):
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
