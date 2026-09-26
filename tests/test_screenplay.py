"""Extracting a screenplay's dialogue, and spotting lines a breakdown dropped."""

from pathlib import Path

from movie_director.stages.screenplay import extract_dialogue, missing_dialogue

SAMPLE = (Path(__file__).resolve().parents[1] / "deploy" / "sample-script.txt").read_text()

SCRIPT = """INT. HOTEL LOBBY - NIGHT

Rain hammers the windows. MARLOWE steps inside.

MARLOWE
You never called me back.

VIVIAN (V.O.)
(quietly)
I was busy.
Busy forgetting you.

CUT TO:

EXT. STREET - LATER
"""


def test_cues_and_lines_are_extracted_in_order() -> None:
    assert extract_dialogue(SCRIPT) == [
        ("MARLOWE", "You never called me back."),
        ("VIVIAN", "I was busy. Busy forgetting you."),
    ]


def test_scene_headings_and_transitions_are_not_cues() -> None:
    speakers = [speaker for speaker, _ in extract_dialogue(SCRIPT)]
    assert not any(s.startswith(("INT", "EXT", "CUT")) for s in speakers)


def test_prose_scripts_yield_nothing_and_are_left_unchecked() -> None:
    assert extract_dialogue("Marlowe steps in from the rain and looks at the desk.") == []


def test_the_shipped_sample_script_has_its_line() -> None:
    assert extract_dialogue(SAMPLE) == [("MARLOWE", "You never called me back.")]


def test_a_dropped_line_is_reported() -> None:
    lines = extract_dialogue(SCRIPT)
    assert missing_dialogue(lines, ["You never called me back."]) == [lines[1]]


def test_split_or_tidied_lines_still_count() -> None:
    """A model may split a line across shots or tidy it; that is not a loss."""
    lines = [("VIVIAN", "I was busy. Busy forgetting you.")]
    assert missing_dialogue(lines, ["I was busy.", "Busy forgetting you!"]) == []


def test_nothing_is_missing_when_everything_is_spoken() -> None:
    lines = extract_dialogue(SCRIPT)
    assert missing_dialogue(lines, [text for _, text in lines]) == []
