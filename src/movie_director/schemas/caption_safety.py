"""Enforcement of the caption-safety invariant.

Video models hallucinate garbled on-screen subtitles when dialogue or text directives are mixed
into a visual scene description. `specs/mission.md` makes keeping them apart a data-contract
invariant rather than a prompting convention, and this module is where that is enforced.

It is deliberately a named-rule engine rather than a single regex buried in a validator:

* Phase 6 feeds `format_violations` output back to the Director model when its output is rejected,
  so messages have to be instructive enough for a model to repair its own response.
* Phase 9 reuses the same rule names for the evaluator's burned-in-text criterion.

Rules err toward permissiveness on ordinary visual language. A false positive blocks a legitimate
noir prompt ("a neon sign flickers above the door"); a false negative produces one unusable clip
that the evaluator is expected to catch anyway.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

__all__ = [
    "INTENDED_TEXT_RULES",
    "RULES",
    "CaptionSafetyRule",
    "CaptionSafetyViolation",
    "assert_caption_safe",
    "find_violations",
    "format_violations",
]


@dataclass(frozen=True, slots=True)
class CaptionSafetyRule:
    """One named pattern that must not appear in a visual prompt."""

    name: str
    pattern: re.Pattern[str]
    explanation: str
    remedy: str


@dataclass(frozen=True, slots=True)
class CaptionSafetyViolation:
    """A single rule match, with enough context to repair the offending text."""

    rule: CaptionSafetyRule
    matched_text: str
    position: int


_SCREEN_TEXT_TERMS: Final[str] = "|".join(
    (
        r"sub-?titles?",
        r"closed captions?",
        r"captions?",
        r"text overlay",
        r"overlay text",
        r"on-?screen text",
        r"title cards?",
        r"inter-?titles?",
        r"lower thirds?",
        r"watermarks?",
        r"end credits",
        r"opening credits",
    )
)

_TEXT_SURFACES: Final[str] = (
    r"sign|banner|poster|screen|label|placard|note|letter|newspaper|plaque"
    r"|form|folder|file|tab|header|page|document|cover|card|ledger|dossier"
)
_TEXT_VERBS: Final[str] = (
    r"reads?|reading|says?|saying|spells?|spelling|written|inscribed|emblazoned"
)

RULES: Final[tuple[CaptionSafetyRule, ...]] = (
    CaptionSafetyRule(
        name="quoted-speech",
        pattern=re.compile(r"[\"“«][^\"”»]{3,}[\"”»]"),
        explanation="a quoted run of text, which reads to the model as words to render on screen",
        remedy="move the spoken words into a DialogueLine and leave the visual prompt describing "
        "only what is seen",
    ),
    CaptionSafetyRule(
        name="screen-text-directive",
        pattern=re.compile(rf"\b(?:{_SCREEN_TEXT_TERMS})\b", re.IGNORECASE),
        explanation="an explicit instruction to place text on screen",
        remedy="delete the directive; on-screen text is never wanted, and suppression belongs in "
        "the take's negative prompt rather than the visual prompt",
    ),
    CaptionSafetyRule(
        name="text-rendering-verb",
        pattern=re.compile(
            rf"\b(?:{_TEXT_SURFACES})\b(?:\W+\w+){{0,3}}\W+\b(?:{_TEXT_VERBS})\b",
            re.IGNORECASE,
        ),
        explanation="a surface described as bearing legible words, which the model will try to "
        "render as text",
        remedy="describe the object without its wording, e.g. 'a weathered neon sign' rather than "
        "'a sign reading CLOSED'",
    ),
    CaptionSafetyRule(
        name="single-quoted-text",
        # Bounded by non-letters so apostrophes ("Jonathan's", "the blinds' edge") never match.
        pattern=re.compile(r"(?<![\w'\u2019])['\u2018][^'\u2018\u2019\n]{1,60}['\u2019](?![\w'])"),
        explanation="a phrase in single quotes, which reads to the model as words to render",
        remedy="describe the object without its wording, or, if the script requires the text to "
        "be read, put the exact text in on_screen_text instead",
    ),
    CaptionSafetyRule(
        name="text-on-surface",
        pattern=re.compile(
            rf"\b(?:written|printed|stamped|inscribed|scrawled|typed)\b\s+(?:on|onto|across)\b"
            rf"(?:\W+\w+){{0,3}}\W+\b(?:{_TEXT_SURFACES})s?\b",
            re.IGNORECASE,
        ),
        explanation="words described as written on a surface, which the model will render as text",
        remedy="describe the surface without its writing, or put required text in on_screen_text",
    ),
    CaptionSafetyRule(
        name="named-text",
        pattern=re.compile(
            r"\b(?:labell?ed|titled|marked|stamped|headed)\b\s*:?\s*['\"\u2018\u201c]",
            re.IGNORECASE,
        ),
        explanation="an object described by the exact words printed on it",
        remedy="describe the object without its wording, or, if the script requires the text to "
        "be read, put the exact text in on_screen_text instead",
    ),
    CaptionSafetyRule(
        name="speaker-attribution",
        pattern=re.compile(r"(?m)^\s*[A-Z][A-Z' .\-]{1,30}:\s"),
        explanation="a screenplay-style speaker cue, which belongs to dialogue rather than to the "
        "description of the frame",
        remedy="move the line into a DialogueLine with the speaker in its `character` field",
    ),
)


INTENDED_TEXT_RULES: Final[frozenset[str]] = frozenset(
    {
        "screen-text-directive",
        "text-rendering-verb",
        "named-text",
        "single-quoted-text",
        "text-on-surface",
    }
)
"""Rules waived for a shot that carries explicit, intended `on_screen_text` (a title card, a sign
the audience must read). Describing such a shot honestly means saying "title card" or "a sign
reading". Quoted speech and speaker cues stay forbidden regardless: dialogue never belongs in the
picture, intended text or not."""


def find_violations(
    text: str, *, allow: frozenset[str] = frozenset()
) -> list[CaptionSafetyViolation]:
    """Return every rule violation in `text`, in the order the rules are defined."""
    violations: list[CaptionSafetyViolation] = []
    for rule in RULES:
        if rule.name in allow:
            continue
        for match in rule.pattern.finditer(text):
            violations.append(
                CaptionSafetyViolation(
                    rule=rule,
                    matched_text=match.group(0).strip(),
                    position=match.start(),
                )
            )
    return violations


def format_violations(violations: list[CaptionSafetyViolation], *, field: str) -> str:
    """Render violations as a message a model can act on to repair its own output."""
    header = (
        f"{field} violates the caption-safety invariant: a visual prompt must describe only what "
        f"is seen, never words to be rendered on screen."
    )
    lines = [header, ""]
    for violation in violations:
        lines.append(
            f"- [{violation.rule.name}] found {violation.matched_text!r} at character "
            f"{violation.position}: {violation.rule.explanation}. "
            f"Fix: {violation.rule.remedy}."
        )
    return "\n".join(lines)


def assert_caption_safe(text: str, *, field: str, allow: frozenset[str] = frozenset()) -> str:
    """Return `text` unchanged, or raise `ValueError` describing every violation.

    Shaped to be used directly as a Pydantic field validator.
    """
    violations = find_violations(text, allow=allow)
    if violations:
        raise ValueError(format_violations(violations, field=field))
    return text
