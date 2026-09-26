"""DraftShot and Shot must reject the same things.

The Director's wire schema validates identically to the domain model so that a caption-safety
failure surfaces during adapter validation, with feedback, rather than at assembly time. That
duplication is only safe while the two genuinely agree -- this is the test that keeps them honest.
"""

import pytest
from pydantic import ValidationError

from movie_director.schemas import DialogueLine, Shot
from movie_director.stages import DraftDialogueLine, DraftShot

OFFENDING_PROMPTS = [
    'the detective leans in, "you never called me back"',
    "wide shot of the pier, subtitles along the bottom",
    "an establishing shot with an opening credits overlay",
    "a sign reading CLOSED swings in the wind",
    "a newspaper on the desk says the mayor resigned",
    "MARLOWE: she walked in out of the rain",
]

CLEAN_PROMPTS = [
    "a neon sign flickers above the door",
    "rain-slicked street reflects the streetlight",
    "the detective's office, blinds drawn, dust in the lamplight",
]

LEAKING_PROMPTS = [
    "he crosses the lobby, you never called me back, and the door swings shut",
    "he crosses the lobby YOU NEVER CALLED ME BACK and the door swings shut",
    "he crosses the lobby you   never called  me back the door swings shut",
    "he crosses the lobby, you never called me back! the door swings shut",
]

LINE = "You never called me back."


@pytest.mark.parametrize("visual_prompt", OFFENDING_PROMPTS)
def test_both_models_reject_the_same_lexical_violations(visual_prompt: str) -> None:
    with pytest.raises(ValidationError):
        Shot(id="s", index=0, visual_prompt=visual_prompt)
    with pytest.raises(ValidationError):
        DraftShot(visual_prompt=visual_prompt)


@pytest.mark.parametrize("visual_prompt", CLEAN_PROMPTS)
def test_both_models_accept_the_same_clean_prompts(visual_prompt: str) -> None:
    assert Shot(id="s", index=0, visual_prompt=visual_prompt).visual_prompt == visual_prompt
    assert DraftShot(visual_prompt=visual_prompt).visual_prompt == visual_prompt


@pytest.mark.parametrize("visual_prompt", LEAKING_PROMPTS)
def test_both_models_reject_the_same_dialogue_leaks(visual_prompt: str) -> None:
    with pytest.raises(ValidationError, match="contains the dialogue spoken by"):
        Shot(
            id="s",
            index=0,
            visual_prompt=visual_prompt,
            dialogue=(DialogueLine(character="Marlowe", text=LINE),),
            characters=("Marlowe",),
        )
    with pytest.raises(ValidationError, match="contains the dialogue spoken by"):
        DraftShot(
            visual_prompt=visual_prompt,
            dialogue=(DraftDialogueLine(character="Marlowe", text=LINE),),
            characters=("Marlowe",),
        )


def test_the_domain_shot_still_rejects_an_unlisted_speaker() -> None:
    with pytest.raises(ValidationError, match="Every speaker must be listed"):
        Shot(
            id="s",
            index=0,
            visual_prompt="a quiet street",
            dialogue=(DialogueLine(character="Evelyn", text="Take a seat."),),
            characters=("Marlowe",),
        )


def test_the_draft_repairs_an_unlisted_speaker_instead_of_rejecting() -> None:
    """Deliberate divergence, found on real hardware in Phase 11.

    A real model kept omitting speakers from `characters` and, once, satisfied the validator by
    deleting the dialogue. The draft now repairs the bookkeeping; the domain model stays strict.
    """
    draft = DraftShot(
        visual_prompt="a quiet street",
        dialogue=(DraftDialogueLine(character="Evelyn", text="Take a seat."),),
        characters=("Marlowe",),
    )
    assert draft.characters == ("Marlowe", "Evelyn")
    shot = draft.to_shot(shot_id="s", index=0, default_duration=12.0)
    assert shot.characters == ("Marlowe", "Evelyn")


def test_screenplay_caps_resolve_to_the_listed_spelling() -> None:
    draft = DraftShot.model_validate(
        {
            "visual_prompt": "a quiet street",
            "dialogue": [{"character": "MARLOWE", "text": "You never called me back."}],
            "characters": ["Marlowe"],
        }
    )
    assert draft.characters == ("Marlowe",), "no duplicate character for a case difference"
    assert draft.dialogue[0].character == "Marlowe"


def test_a_speaker_with_empty_characters_is_listed() -> None:
    """The exact reply that exhausted the re-ask budget on the GX10."""
    draft = DraftShot.model_validate(
        {
            "visual_prompt": "Close on Marlowe at the desk",
            "dialogue": [{"character": "Marlowe", "text": "You never called me back."}],
            "characters": [],
        }
    )
    assert draft.characters == ("Marlowe",)


def test_the_leakage_check_has_a_single_implementation() -> None:
    """Both validators must route through the same function, not two copies of the logic."""
    import inspect

    from movie_director.schemas import shot as shot_module
    from movie_director.stages import director as director_module

    for module, name in ((shot_module, "Shot"), (director_module, "DraftShot")):
        source = inspect.getsource(getattr(module, name)._dialogue_does_not_leak_into_visual_prompt)
        assert "find_dialogue_leak" in source, f"{name} does not call the shared helper"
