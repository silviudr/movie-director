"""The Shot contract: round-tripping, caption safety, and dialogue leakage."""

import pytest
from pydantic import ValidationError

from movie_director.schemas import DEFAULT_SHOT_DURATION_SECONDS, DialogueLine, Shot, SoundCue


def _shot(**overrides: object) -> Shot:
    defaults: dict[str, object] = {
        "id": "shot-001",
        "index": 0,
        "visual_prompt": "a low-angle shot of a man in a trench coat crossing an empty lobby",
        "dialogue": (DialogueLine(character="Marlowe", text="You never called me back."),),
        "sound": (SoundCue(description="rain against the lobby windows"),),
        "characters": ("Marlowe",),
    }
    return Shot.model_validate(defaults | overrides)


def test_valid_shot_round_trips_unchanged() -> None:
    shot = _shot()
    assert Shot.model_validate_json(shot.model_dump_json()) == shot


def test_duration_defaults_to_the_single_source_constant() -> None:
    assert _shot().duration_seconds == DEFAULT_SHOT_DURATION_SECONDS


@pytest.mark.parametrize(
    "visual_prompt",
    [
        'the detective leans in, "you never called me back"',
        "wide shot of the pier, subtitles along the bottom",
        "a sign reading CLOSED swings in the wind",
        "MARLOWE: she walked in out of the rain",
    ],
)
def test_caption_unsafe_visual_prompt_is_rejected(visual_prompt: str) -> None:
    with pytest.raises(ValidationError, match="caption-safety invariant"):
        _shot(visual_prompt=visual_prompt, dialogue=(), characters=())


@pytest.mark.parametrize(
    "visual_prompt",
    [
        "he crosses the lobby, you never called me back, and the door swings shut",
        "he crosses the lobby YOU NEVER CALLED ME BACK and the door swings shut",
        "he crosses the lobby you   never called  me back the door swings shut",
        "he crosses the lobby, you never called me back! the door swings shut",
    ],
)
def test_dialogue_leaking_into_visual_prompt_is_rejected(visual_prompt: str) -> None:
    """Casing, spacing, and punctuation must not hide the leak."""
    with pytest.raises(ValidationError, match="contains the dialogue spoken by"):
        _shot(visual_prompt=visual_prompt)


def test_short_dialogue_does_not_false_positive_inside_longer_words() -> None:
    """A one-word line like 'No.' must not match inside 'nothing'."""
    shot = _shot(
        visual_prompt="a man with nothing left, staring at the rain",
        dialogue=(DialogueLine(character="Marlowe", text="No."),),
        characters=("Marlowe",),
    )
    assert shot.dialogue[0].text == "No."


def test_speaker_absent_from_characters_is_rejected() -> None:
    with pytest.raises(ValidationError, match="Every speaker must be listed"):
        _shot(
            dialogue=(DialogueLine(character="Evelyn", text="Take a seat."),),
            characters=("Marlowe",),
        )


def test_shot_is_frozen() -> None:
    shot = _shot()
    with pytest.raises(ValidationError):
        shot.visual_prompt = "something else"


def test_shot_forbids_unknown_fields() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        _shot(camera_model="minimax-h3")


@pytest.mark.parametrize("duration", [0.0, 0.5, 61.0, 600.0])
def test_duration_bounds_are_enforced(duration: float) -> None:
    with pytest.raises(ValidationError):
        _shot(duration_seconds=duration)


def test_empty_visual_prompt_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _shot(visual_prompt="")


def test_style_is_caption_checked() -> None:
    with pytest.raises(ValidationError, match="caption-safety invariant"):
        _shot(style="noir, with subtitles along the bottom")


def test_intended_text_lets_a_shot_describe_its_title_card() -> None:
    shot = _shot(
        visual_prompt="A title card on black paper with silver letterpress lettering",
        dialogue=(),
        characters=(),
        on_screen_text="THREE DEATHS, ONE JONATHAN, AND ONE PIE",
    )
    assert shot.on_screen_text.startswith("THREE DEATHS")


def test_without_intended_text_a_title_card_is_still_rejected() -> None:
    with pytest.raises(ValidationError, match="screen-text-directive"):
        _shot(visual_prompt="A title card on black paper", dialogue=(), characters=())


def test_intended_text_never_waives_the_dialogue_rules() -> None:
    """Quoted speech stays forbidden even on a shot that legitimately shows text."""
    with pytest.raises(ValidationError, match="quoted-speech"):
        _shot(
            visual_prompt='A title card; the narrator says "welcome back"',
            dialogue=(),
            characters=(),
            on_screen_text="THE DISCOVERY",
        )


def test_voice_over_lines_still_cannot_leak_into_the_picture() -> None:
    with pytest.raises(ValidationError, match="contains the dialogue spoken by"):
        _shot(
            visual_prompt="The office glows; not all stories resist containment, the papers drift",
            dialogue=(
                DialogueLine(
                    character="Cael", text="Not all stories resist containment.", voice_over=True
                ),
            ),
            characters=("Cael",),
        )
