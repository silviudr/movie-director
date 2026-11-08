"""Repairs found by planning a real script (the Three Deaths intro, 2026-10-05).

Each case is taken from what Qwen3.6 actually returned for that script.
"""

import pytest

from movie_director.stages import DraftShot
from movie_director.stages.director import (
    fit_duration,
    split_screenplay_name,
    strip_parentheticals,
    strip_wrapping_quotes,
)
from movie_director.stages.screenplay import out_of_order_dialogue


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Cael (V.O.)", ("Cael", True)),
        ("CAEL (V.O.)", ("CAEL", True)),
        ("Jonathan (O.S.)", ("Jonathan", True)),
        ("CLAUDE (CONT'D)", ("CLAUDE", False)),
        ("Claude", ("Claude", False)),
        ("Dr. Evelyn Watts", ("Dr. Evelyn Watts", False)),
    ],
)
def test_screenplay_markers_are_not_part_of_a_name(raw: str, expected: tuple[str, bool]) -> None:
    assert split_screenplay_name(raw) == expected


def test_the_real_shot_21_becomes_a_voice_over_by_cael() -> None:
    """The Director copied `(V.O.)` into the name and left voice_over off."""
    draft = DraftShot.model_validate(
        {
            "visual_prompt": "Black screen. A faint, ghostly outline of the red cabinet fades.",
            "characters": ["Cael (V.O.)"],
            "dialogue": [
                {
                    "character": "Cael (V.O.)",
                    "text": "Not all stories resist containment.",
                    "voice_over": False,
                }
            ],
        }
    )
    assert draft.characters == ("Cael",)
    assert draft.dialogue[0].character == "Cael"
    assert draft.dialogue[0].voice_over is True


def test_delivery_notes_are_not_spoken() -> None:
    draft = DraftShot.model_validate(
        {
            "visual_prompt": "Medium close-up on Claude",
            "characters": ["Claude"],
            "dialogue": [
                {
                    "character": "Claude",
                    "text": "(softening slightly) That depends entirely on you.",
                }
            ],
        }
    )
    assert draft.dialogue[0].text == "That depends entirely on you."


def test_a_line_that_is_only_a_parenthetical_is_kept_rather_than_emptied() -> None:
    assert strip_parentheticals("(beat)") == ""
    draft = DraftShot.model_validate(
        {
            "visual_prompt": "Close on Claude",
            "characters": ["Claude"],
            "dialogue": [{"character": "Claude", "text": "(beat)"}],
        }
    )
    assert draft.dialogue[0].text == "(beat)", "never produce an empty line; leave it visible"


def test_wrapping_quotes_are_punctuation_not_text() -> None:
    assert (
        strip_wrapping_quotes('"Stories refuse containment..."') == "Stories refuse containment..."
    )
    assert strip_wrapping_quotes('""Doubled""') == "Doubled"
    assert strip_wrapping_quotes("THE DISCOVERY.") == "THE DISCOVERY."


@pytest.mark.parametrize(
    ("planned", "words", "expected"),
    [
        (8.0, 0, 8.0),  # no dialogue: unchanged
        (8.0, 8, 8.0),  # short line fits
        (8.0, 30, 13.0),  # Claude's monologue: 30 / 2.5 + 1
        (8.0, 60, 15.0),  # capped at what H3 can render
        (20.0, 10, 20.0),  # never shortened
    ],
)
def test_a_shot_is_lengthened_to_fit_its_dialogue(
    planned: float, words: int, expected: float
) -> None:
    assert fit_duration(planned, words=words) == pytest.approx(expected)


def test_a_moved_line_is_detected() -> None:
    script = [
        ("CLAUDE", "But no. Budget cuts. Just make do."),
        ("JONATHAN", "For a bureaucratic nightmare, you're not terrible at your job."),
        ("CLAUDE", "And for a noir detective, you're surprisingly perceptive."),
    ]
    spoken = [
        "For a bureaucratic nightmare, you're not terrible at your job.",
        "But no. Budget cuts. Just make do.",
        "And for a noir detective, you're surprisingly perceptive.",
    ]
    assert out_of_order_dialogue(script, spoken) == [script[1]], "Jonathan's line moved earlier"
    assert out_of_order_dialogue(script, [text for _, text in script]) == []


def test_a_speaker_the_picture_never_names_is_heard_off_screen() -> None:
    """The real v3 shot 011: an insert of folders while Jonathan asks his question. Every take was
    rejected for not showing him."""
    draft = DraftShot.model_validate(
        {
            "visual_prompt": "Insert shots: Color-coded folders with tabs. Slow lateral track.",
            "characters": ["JONATHAN"],
            "dialogue": [{"character": "JONATHAN", "text": "What is all that?"}],
        }
    )
    shot = draft.to_shot(shot_id="s", index=0, default_duration=8.0)
    assert shot.dialogue[0].voice_over is True


def test_a_speaker_the_picture_names_stays_on_screen() -> None:
    draft = DraftShot.model_validate(
        {
            "visual_prompt": "Two-shot over Jonathan's shoulder, settling on Claude.",
            "characters": ["JONATHAN", "CLAUDE"],
            "dialogue": [{"character": "JONATHAN", "text": "How long have you been here?"}],
        }
    )
    shot = draft.to_shot(shot_id="s", index=0, default_duration=8.0)
    assert shot.dialogue[0].voice_over is False


def test_a_repeated_short_line_is_not_out_of_order() -> None:
    """Episode 1, part 1: Deea says "I know." twice. Every plan was rejected because the second
    one was located at the first."""
    script = [
        ("CAEL", "...Oh."),
        ("DEEA", "I know."),
        ("CAEL", "This is..."),
        ("DEEA", "I know."),
        ("CAEL", "You do realize what this means, right?"),
        ("DEEA", "What?"),
    ]
    spoken = [text for _, text in script]
    assert out_of_order_dialogue(script, spoken) == []


def test_a_moved_line_is_still_caught_after_the_fix() -> None:
    script = [
        ("JONATHAN", "You know, for a bureaucratic nightmare, you're not terrible at your job."),
        ("CLAUDE", "And for a noir detective, you're surprisingly perceptive."),
    ]
    spoken = [script[1][1], script[0][1]]
    assert out_of_order_dialogue(script, spoken) == [script[1]]
