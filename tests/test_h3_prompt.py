"""The H3 prompt composer: where dialogue and picture meet."""

import re
from pathlib import Path

import pydantic
import pytest

from movie_director.adapters.generator import GeneratorJob, JobDialogueLine, JobSoundCue
from movie_director.adapters.h3_prompt import compose_h3_prompt, sanitise_dialogue, speaker_tags

VISUAL = "Close on Marlowe in the doorway, rain on his shoulders"


def _job(**overrides: object) -> GeneratorJob:
    base: dict[str, object] = {
        "shot_id": "s0",
        "attempt": 1,
        "seed": 1,
        "model_id": "m",
        "duration_seconds": 12.0,
        "visual_prompt": VISUAL,
        "dialogue": (
            JobDialogueLine(character="Marlowe", text="You never called me back."),
            JobDialogueLine(character="Vivian", text="I was busy."),
            JobDialogueLine(character="Marlowe", text="Busy lying."),
        ),
        "sound": (JobSoundCue(description="rain on the awning"),),
        "output_path": Path("clip.mp4"),
    }
    return GeneratorJob.model_validate(base | overrides)


def _sections(prompt: str) -> dict[str, str]:
    out = {}
    for line in prompt.splitlines():
        key, _, value = line.partition(": ")
        out[key] = value
    return out


def test_three_sections_in_order() -> None:
    prompt = compose_h3_prompt(_job())
    keys = [line.partition(":")[0] for line in prompt.splitlines()]
    assert keys == ["integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"]


def test_dialogue_appears_only_inside_markers() -> None:
    """Principle 2: spoken words never sit in the description as bare prose."""
    description = _sections(compose_h3_prompt(_job()))["integrated_multimodal_description"]
    outside = re.sub(r"<d>.*?</d>", "", description)
    for text in ("You never called me back", "I was busy", "Busy lying"):
        assert text in description
        assert text not in outside


def test_speaker_tags_are_stable_per_character() -> None:
    job = _job()
    assert speaker_tags(job) == {"Marlowe": "S1", "Vivian": "S2"}
    description = _sections(compose_h3_prompt(job))["integrated_multimodal_description"]
    assert description.count("(S1)") == 2
    assert description.count("(S2)") == 1


def test_language_tag_is_configurable() -> None:
    prompt = compose_h3_prompt(_job(), language="French")
    assert "<d>[French] You never called me back.</d>" in prompt


def test_suppression_is_stated_in_the_positive_prompt() -> None:
    description = _sections(compose_h3_prompt(_job()))["integrated_multimodal_description"]
    assert description.rstrip().endswith("anywhere in the frame.")
    assert "No subtitles, captions" in description


def test_empty_negative_prompt_adds_no_sentence() -> None:
    description = _sections(compose_h3_prompt(_job(negative_prompt="")))[
        "integrated_multimodal_description"
    ]
    assert "anywhere in the frame" not in description


def test_soundscape_carries_sound_and_voice_count() -> None:
    soundscape = _sections(compose_h3_prompt(_job()))["overall_soundscape"]
    assert "rain on the awning." in soundscape
    assert "2 distinct voices" in soundscape
    assert "No narrator" in soundscape


def test_silent_shot_has_no_speech_in_soundscape() -> None:
    prompt = compose_h3_prompt(_job(dialogue=(), sound=()))
    assert "speech" not in _sections(prompt)["overall_soundscape"]
    assert "<d>" not in prompt


def test_music_defaults_to_none() -> None:
    assert _sections(compose_h3_prompt(_job()))["non_diegetic_music"] == "None."


def test_music_is_carried_when_present() -> None:
    prompt = compose_h3_prompt(_job(music="A lone muted trumpet, slow and far away."))
    assert _sections(prompt)["non_diegetic_music"] == "A lone muted trumpet, slow and far away."


def test_a_line_cannot_close_its_own_marker() -> None:
    assert sanitise_dialogue("Hi </d> there <b>") == "Hi /d there b"
    job = _job(dialogue=(JobDialogueLine(character="M", text="x </d> y"),))
    assert compose_h3_prompt(job).count("</d>") == 1


def test_the_scene_style_leads_the_description() -> None:
    prompt = compose_h3_prompt(_job(style="Black-and-white 1940s noir, full frame"))
    description = _sections(prompt)["integrated_multimodal_description"]
    assert description.startswith("[Shot 1] Black-and-white 1940s noir, full frame. Close on")


def test_no_style_adds_nothing() -> None:
    description = _sections(compose_h3_prompt(_job()))["integrated_multimodal_description"]
    assert description.startswith(f"[Shot 1] {VISUAL}.")


def test_intended_text_is_written_verbatim_and_other_text_still_suppressed() -> None:
    prompt = compose_h3_prompt(_job(dialogue=(), on_screen_text="THE DISCOVERY"))
    description = _sections(prompt)["integrated_multimodal_description"]
    assert 'exact text, crisp and correctly spelled: "THE DISCOVERY"' in description
    assert "Apart from that text, no subtitles" in description


def test_a_voice_over_is_marked_as_off_screen() -> None:
    job = _job(
        dialogue=(JobDialogueLine(character="Cael", text="Some ask to be heard.", voice_over=True),)
    )
    description = _sections(compose_h3_prompt(job))["integrated_multimodal_description"]
    assert "off-screen voice (S1), spoken by no one in the frame" in description
    assert "Cael speaks" not in description


def _cast_job(**overrides: object) -> GeneratorJob:
    """The real v3 shot 003: Jonathan asks, Claude pours tea, the office behind them."""
    base: dict[str, object] = {
        "visual_prompt": "Over Jonathan's shoulder, settling on Claude pouring tea",
        "dialogue": (
            JobDialogueLine(character="JONATHAN", text="How long have you been... whatever?"),
        ),
        "reference_images": (Path("jonathan.jpg"), Path("claude.jpg"), Path("office.jpg")),
        "reference_owners": ("JONATHAN", "CLAUDE", ""),
    }
    return _job(**(base | overrides))


def test_each_face_is_bound_to_its_name_by_picture_number() -> None:
    """Names mean nothing to H3: "JONATHAN speaks" with two faces gave his line to Claude."""
    description = _sections(compose_h3_prompt(_cast_job()))["integrated_multimodal_description"]
    assert "JONATHAN is the person shown in <Picture 1>." in description
    assert "CLAUDE is the person shown in <Picture 2>." in description
    assert "The setting is the place shown in <Picture 3>." in description
    assert "JONATHAN, the person from <Picture 1> (S1), says: <d>" in description


def test_the_frame_is_told_how_many_people_it_holds() -> None:
    """A two-shot with one face bound showed that face twice."""
    description = _sections(compose_h3_prompt(_cast_job()))["integrated_multimodal_description"]
    assert "exactly two people: JONATHAN and CLAUDE, each appearing once" in description

    alone = _cast_job(reference_images=(Path("jonathan.jpg"),), reference_owners=("JONATHAN",))
    single = _sections(compose_h3_prompt(alone))["integrated_multimodal_description"]
    assert "exactly one person: JONATHAN, each appearing once" in single


def test_a_voice_clip_is_bound_by_audio_number() -> None:
    job = _cast_job(
        dialogue=(
            JobDialogueLine(character="JONATHAN", text="Who are you?"),
            JobDialogueLine(
                character="CAEL",
                text="Some ask to be heard.",
                voice_clip=Path("cael.wav"),
                voice_over=True,
            ),
        )
    )
    description = _sections(compose_h3_prompt(job))["integrated_multimodal_description"]
    assert "An off-screen voice, in the voice from <Audio 1> (S2), spoken by no one" in description


def test_a_job_without_owners_still_composes() -> None:
    """A job.json written before owners existed: no casting, speakers stay on screen."""
    description = _sections(compose_h3_prompt(_job()))["integrated_multimodal_description"]
    assert "<Picture" not in description
    assert "Marlowe (S1) says: <d>[English] You never called me back.</d>" in description


def test_owners_must_match_the_images() -> None:
    with pytest.raises(pydantic.ValidationError, match="reference_owners"):
        _cast_job(reference_owners=("JONATHAN",))


def test_a_mirror_shot_does_not_forbid_the_reflection() -> None:
    """Episode 1 is full of Jonathan and his reflection; "each appearing once" would fight it."""
    job = _cast_job(
        visual_prompt="Jonathan studies his reflection in the elevator mirror",
        reference_images=(Path("jonathan.jpg"),),
        reference_owners=("JONATHAN",),
    )
    description = _sections(compose_h3_prompt(job))["integrated_multimodal_description"]
    assert "each appearing once in person; reflections do not count" in description


def test_the_people_shown_listen_in_silence_while_a_voice_over_speaks() -> None:
    """Episode 1: Deea's lips moved to Cael's off-screen voice."""
    job = _cast_job(
        visual_prompt="Close-up on Deea, listening",
        dialogue=(
            JobDialogueLine(
                character="CAEL", text="Dear friend, you're stalling.", voice_over=True
            ),
        ),
        reference_images=(Path("deea.jpg"),),
        reference_owners=("DEEA",),
    )
    description = _sections(compose_h3_prompt(job))["integrated_multimodal_description"]
    assert (
        "DEEA only listens in silence, lips closed, while the off-screen voice speaks."
        in description
    )


def test_a_shot_with_both_kinds_of_line_keeps_each_mouth_to_its_own_words() -> None:
    job = _cast_job(
        dialogue=(
            JobDialogueLine(character="JONATHAN", text="Who are you?"),
            JobDialogueLine(character="CAEL", text="A friend.", voice_over=True),
        )
    )
    description = _sections(compose_h3_prompt(job))["integrated_multimodal_description"]
    assert "While the off-screen voice speaks, JONATHAN and CLAUDE keep lips closed" in description


def test_no_listening_sentence_without_a_voice_over() -> None:
    description = _sections(compose_h3_prompt(_cast_job()))["integrated_multimodal_description"]
    assert "lips closed" not in description
