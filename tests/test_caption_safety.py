"""Every rule must fire when it should, and stay silent on ordinary noir prose."""

import pytest

from movie_director.schemas.caption_safety import (
    RULES,
    assert_caption_safe,
    find_violations,
    format_violations,
)

TRIPS_RULE = [
    ("quoted-speech", 'the detective leans in, "you never called me back"'),
    ("quoted-speech", "a close shot of her face, “it was always you”"),
    ("screen-text-directive", "wide shot of the pier, subtitles along the bottom"),
    ("screen-text-directive", "an establishing shot with an opening credits overlay"),
    ("screen-text-directive", "moody interior, lower third introducing the character"),
    ("text-rendering-verb", "a sign reading CLOSED swings in the wind"),
    ("text-rendering-verb", "a newspaper on the desk says the mayor resigned"),
    ("text-rendering-verb", "a brass plaque inscribed with the firm's name"),
    ("named-text", "folders labeled 'Fourth-Wall Violators' fan across the desk"),
    ("named-text", 'a dossier titled "Pending Existential Crises" sits open'),
    ("single-quoted-text", "folders are visible: 'Fourth-Wall Violators', 'Excessive Smoldering'"),
    ("text-on-surface", "the camera pushes in on the number 17 written on a header"),
    ("text-rendering-verb", "a form reading APPROVED sits on the blotter"),
    ("speaker-attribution", "MARLOWE: she walked in out of the rain"),
    ("speaker-attribution", "DR. EVELYN WATTS: take a seat"),
]

CLEAN_PROMPTS = [
    "a neon sign flickers above the door",
    "rain-slicked street reflects the streetlight",
    "the detective's office, blinds drawn, dust in the lamplight",
    "a low-angle shot of a man in a trench coat crossing an empty lobby",
    "cigarette smoke curls through a shaft of light from a half-open door",
    "close on her hands, trembling, as she sets down the glass",
    "a black sedan idles at the kerb, wipers beating against the downpour",
    "Close up on Jonathan's face, the blinds' shadows striping his collar",
    "Claude's hands re-file a folder with inhuman squareness",
    "a form stamps itself and the blue seal glows",
]


@pytest.mark.parametrize(("rule_name", "text"), TRIPS_RULE)
def test_rule_fires_on_offending_text(rule_name: str, text: str) -> None:
    triggered = {violation.rule.name for violation in find_violations(text)}
    assert rule_name in triggered, f"{rule_name} did not fire on {text!r}"


@pytest.mark.parametrize("text", CLEAN_PROMPTS)
def test_clean_prompts_trip_no_rule(text: str) -> None:
    violations = find_violations(text)
    assert violations == [], f"false positive on {text!r}: {[v.rule.name for v in violations]}"


def test_every_rule_has_coverage() -> None:
    """Guard against a rule being added without a test that exercises it."""
    covered = {rule_name for rule_name, _ in TRIPS_RULE}
    defined = {rule.name for rule in RULES}
    assert defined == covered, f"rules without coverage: {sorted(defined - covered)}"


def test_rule_names_are_unique() -> None:
    names = [rule.name for rule in RULES]
    assert len(names) == len(set(names))


def test_format_violations_names_rule_and_quotes_the_span() -> None:
    text = "a sign reading CLOSED swings in the wind"
    message = format_violations(find_violations(text), field="visual_prompt")
    assert "text-rendering-verb" in message
    assert "sign reading" in message
    assert "Fix:" in message
    assert "visual_prompt" in message


def test_assert_caption_safe_returns_text_unchanged_when_clean() -> None:
    text = "a neon sign flickers above the door"
    assert assert_caption_safe(text, field="visual_prompt") == text


def test_assert_caption_safe_raises_with_every_violation_listed() -> None:
    text = 'a sign reading CLOSED, subtitles below, "get out"'
    with pytest.raises(ValueError) as excinfo:  # noqa: PT011
        assert_caption_safe(text, field="visual_prompt")
    message = str(excinfo.value)
    for rule_name in ("quoted-speech", "screen-text-directive", "text-rendering-verb"):
        assert rule_name in message
