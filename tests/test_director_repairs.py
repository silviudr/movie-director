"""Repairs found by planning a real script (the Three Deaths intro, 2026-10-05).

Each case is taken from what Qwen3.6 actually returned for that script.
"""

from typing import Any

import pytest

from movie_director.schemas.scene import Scene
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


@pytest.mark.parametrize("text", ["(beat)", "...", " — "])
def test_a_line_with_no_words_is_not_dialogue(text: str) -> None:
    """Episode 1 part 8 planned "Jonathan: ..." for a silent beat; H3 would voice it."""
    assert strip_parentheticals("(beat)") == ""
    draft = DraftShot.model_validate(
        {
            "visual_prompt": "Close on Claude",
            "characters": ["Claude"],
            "dialogue": [{"character": "Claude", "text": text}],
        }
    )
    assert draft.dialogue == ()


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


def test_an_overfull_shot_is_split_into_takes_that_fit() -> None:
    """Episode 1 part 4: five lines, about seventy words, in one 15-second shot."""
    from movie_director.schemas.shot import DialogueLine, Shot
    from movie_director.stages.director import split_overfull_shots

    lines = tuple(
        DialogueLine(character="DEEA", text=" ".join(["word"] * 20) + f" {n}.") for n in range(4)
    )
    shot = Shot(
        id="p-shot-000",
        index=0,
        visual_prompt="Deea in a corridor",
        dialogue=lines,
        characters=("DEEA",),
        on_screen_text="",
        duration_seconds=15.0,
    )
    after = Shot(
        id="p-shot-001", index=1, visual_prompt="A notice board", characters=(), duration_seconds=4
    )
    split = split_overfull_shots([shot, after], scene_id="p", default_duration=8.0)
    assert [s.id for s in split] == [
        "p-shot-000",
        "p-shot-001",
        "p-shot-002",
        "p-shot-003",
        "p-shot-004",
    ]
    assert [len(s.dialogue) for s in split[:4]] == [1, 1, 1, 1]
    assert all(len(" ".join(d.text for d in s.dialogue).split()) <= 35 for s in split)
    assert split[1].visual_prompt.startswith("Continuing the same moment")
    assert split[-1].visual_prompt == "A notice board"


def test_a_line_spoken_twice_is_reported_unless_the_script_repeats_it() -> None:
    from movie_director.stages.screenplay import repeated_dialogue

    script = [
        ("DEEA", "I know."),
        ("CAEL", "This is..."),
        ("DEEA", "I know."),
        ("JONATHAN", "With such hands..."),
    ]
    spoken = ["I know.", "This is...", "I know.", "With such hands...", "With such hands..."]
    assert repeated_dialogue(script, spoken) == ["With such hands..."]


@pytest.mark.parametrize(
    ("prompt", "text", "name", "shown"),
    [
        ("A banner hangs over the door", "", "Ann", False),
        ("Ann waits under a banner", "", "Ann", True),
        ("Jonathan holds up his badge", "JONATHAN", "Jonathan", True),
        (
            "Title card: THREE DEATHS, ONE JONATHAN, AND ONE PIE",
            "THREE DEATHS, ONE JONATHAN, AND ONE PIE",
            "Jonathan",
            False,
        ),
        ("A folder labelled 'Jonathan M.' on the desk", "", "Jonathan", False),
    ],
)
def test_who_a_prompt_shows_is_judged_by_whole_words_outside_written_text(
    prompt: str, text: str, name: str, shown: bool
) -> None:
    from movie_director.stages.screenplay import names_person

    assert names_person(prompt, name, on_screen_text=text) is shown


def test_a_split_take_drops_an_off_screen_speaker_it_does_not_hear_and_keeps_its_text() -> None:
    """Episode 1 part 4: half of a split shot listed Cael without his lines, so he became a
    silent visible person whose face was demanded."""
    from movie_director.schemas.shot import DialogueLine, Shot
    from movie_director.stages.director import split_overfull_shots

    deea = DialogueLine(character="DEEA", text=" ".join(["word"] * 30) + ".")
    cael = DialogueLine(character="CAEL", text=" ".join(["other"] * 30) + ".", voice_over=True)
    shot = Shot(
        id="p-shot-000",
        index=0,
        visual_prompt="Deea reads a title card",
        dialogue=(deea, cael),
        characters=("DEEA", "CAEL"),
        on_screen_text="OBSERVATION LOGGED",
        duration_seconds=15.0,
    )
    first, second = split_overfull_shots([shot], scene_id="p", default_duration=8.0)
    assert first.characters == ("DEEA",)
    assert second.characters == ("DEEA", "CAEL")
    assert first.on_screen_text == second.on_screen_text == "OBSERVATION LOGGED"


def test_intended_text_with_angle_brackets_is_refused_rather_than_altered() -> None:
    import pydantic

    from movie_director.schemas.shot import Shot

    with pytest.raises(pydantic.ValidationError, match="angle brackets"):
        Shot(id="s", index=0, visual_prompt="A blackboard", on_screen_text="2 < 3")


def test_a_line_split_across_shots_is_not_out_of_order() -> None:
    """The reviewer's case: no fragment covers half the line alone, but an earlier line does."""
    script = [
        ("A", "I saw a bird nearby."),
        ("B", "Open the door."),
        ("A", "I saw a red green blue bird nearby."),
    ]
    spoken = ["I saw a bird nearby.", "Open the door.", "I saw a", "red green blue", "bird nearby."]
    assert out_of_order_dialogue(script, spoken) == []


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        (
            "Close-up on Deea's face. The amber light reflects in her pupils.",
            "Close-up on Deea's face.",
        ),
        (
            "Medium shot. Deea's eyes light up with determination. She gestures emphatically.",
            "Medium shot. She gestures emphatically.",
        ),
        (
            "Close-up on Deea. Her eyes are wide, reflecting the screen. She looks disturbed.",
            "Close-up on Deea. She looks disturbed.",
        ),
        ("Extreme close-up on the eyes of the reflection in the mirror.", None),
        ("Deea rubs her eyes, sleepy.", None),
    ],
)
def test_light_in_the_eyes_is_removed_from_the_description(
    prompt: str, expected: str | None
) -> None:
    """Episode 1: figures of speech about light in Deea's eyes gave her glowing eyes."""
    from movie_director.stages.director import strip_eye_light

    assert strip_eye_light(prompt) == (expected if expected is not None else prompt)


def test_the_director_repairs_eye_light_in_its_own_drafts() -> None:
    draft = DraftShot.model_validate(
        {
            "visual_prompt": "Close-up on Deea. The amber light reflects in her pupils.",
            "characters": ["Deea"],
        }
    )
    assert draft.visual_prompt == "Close-up on Deea."


def _assemble(
    director_kwargs: dict[str, Any], shots: list[dict[str, object]], script: str = ""
) -> Scene:
    from movie_director.stages.director import Director, DirectorResponse

    director = Director(object(), **director_kwargs)  # type: ignore[arg-type]
    response = DirectorResponse.model_validate(
        {"title": "T", "style": "the model's own look", "shots": shots}
    )
    return director._assemble(response, scene_id="p", source_text=script)


def test_a_silent_character_with_a_face_is_listed_when_the_picture_names_them() -> None:
    """Episode 2 part 7: Jonathan is in nearly every shot but only Cael speaks, so the Director
    never knew him and his face was never sent."""
    scene = _assemble(
        {"cast": ("jonathan", "fiona")},
        [
            {
                "visual_prompt": "Jonathan grips the elevator handrail.",
                "dialogue": [
                    {
                        "character": "CAEL",
                        "text": "This is not normal elevator behavior.",
                        "voice_over": True,
                    }
                ],
                "characters": ["CAEL"],
            }
        ],
        script="CAEL (V.O.)\nThis is not normal elevator behavior.\n",
    )
    assert "jonathan" in scene.shots[0].characters
    assert "fiona" not in scene.shots[0].characters


def test_a_configured_style_replaces_whatever_the_model_proposed() -> None:
    scene = _assemble(
        {"style": "1940s film noir, black and white"},
        [{"visual_prompt": "An empty street at night."}],
    )
    assert scene.shots[0].style == "1940s film noir, black and white"
    plain = _assemble({}, [{"visual_prompt": "An empty street at night."}])
    assert plain.shots[0].style == "the model's own look"


def test_the_director_is_told_the_cast_and_the_fixed_look() -> None:
    from movie_director.stages.prompts import director_user_prompt

    text = director_user_prompt(
        "INT. ROOM", target_duration_seconds=8.0, cast=["jonathan", "tom"], style="noir"
    )
    assert "jonathan, tom" in text
    assert "even if they do not speak" in text
    assert "use exactly this as `style`: noir" in text
    assert "reference faces" not in director_user_prompt("INT. ROOM", target_duration_seconds=8.0)
