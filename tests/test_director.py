"""The Director: breakdown, assembly, and the re-ask loop.

Drives a real VllmClient over MockTransport, so the prompt, the structured-output request, the
validation failure and the corrective turn are all genuinely exercised.
"""

import json
from collections.abc import Callable

import httpx
import pytest

from movie_director.adapters import HttpRetrySettings, VllmClient, VllmRequestError
from movie_director.config import VllmRoleSettings
from movie_director.schemas import DEFAULT_SHOT_DURATION_SECONDS
from movie_director.stages import DIRECTOR_SYSTEM_PROMPT, Director, DirectorError
from tests.fixtures import load_fixture

Handler = Callable[[httpx.Request], httpx.Response]
NO_WAIT = HttpRetrySettings(max_attempts=1, initial_backoff_seconds=0.0, max_backoff_seconds=0.0)

SCRIPT = "INT. LOBBY - NIGHT\nMarlowe steps in from the rain. He looks at the empty desk."


def _replaying(*fixtures: str) -> tuple[Handler, list[httpx.Request]]:
    """Answer with each fixture in turn; repeat the last one once exhausted."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        name = fixtures[min(len(seen) - 1, len(fixtures) - 1)]
        return httpx.Response(200, json=load_fixture(f"vllm/{name}.json"))

    return handler, seen


def _director(handler: Handler, **kwargs: object) -> Director:
    client = VllmClient(
        "director",
        VllmRoleSettings(model_id="test-model"),
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        retry=NO_WAIT,
    )
    return Director(client, **kwargs)  # type: ignore[arg-type]


def _messages(request: httpx.Request) -> list[dict[str, object]]:
    body: dict[str, object] = json.loads(request.content)
    messages: list[dict[str, object]] = body["messages"]  # type: ignore[assignment]
    return messages


@pytest.mark.asyncio
async def test_a_valid_reply_becomes_a_scene() -> None:
    handler, _ = _replaying("director_valid")
    scene = await _director(handler).direct(SCRIPT, scene_id="scene-001")

    assert scene.id == "scene-001"
    assert scene.title == "Cold Open"
    assert len(scene.shots) == 2


@pytest.mark.asyncio
async def test_ids_and_indices_are_generated_by_the_caller() -> None:
    """The model is deliberately not asked to invent identifiers or keep a sequence."""
    handler, _ = _replaying("director_valid")
    scene = await _director(handler).direct(SCRIPT, scene_id="scene-001")

    assert [s.index for s in scene.shots] == [0, 1]
    assert [s.id for s in scene.shots] == ["scene-001-shot-000", "scene-001-shot-001"]


@pytest.mark.asyncio
async def test_source_text_is_preserved() -> None:
    handler, _ = _replaying("director_valid")
    scene = await _director(handler).direct(SCRIPT, scene_id="scene-001")
    assert scene.source_text == SCRIPT


@pytest.mark.asyncio
async def test_dialogue_and_sound_survive_assembly() -> None:
    handler, _ = _replaying("director_valid")
    scene = await _director(handler).direct(SCRIPT, scene_id="scene-001")
    first = scene.shots[0]
    assert first.dialogue[0].character == "Marlowe"
    assert first.dialogue[0].text == "You never called me back."
    assert first.sound[0].description == "rain drumming on the awning"
    assert "You never called me back" not in first.visual_prompt


@pytest.mark.asyncio
async def test_missing_duration_falls_back_to_the_configured_target() -> None:
    handler, _ = _replaying("director_no_duration")
    scene = await _director(handler, target_duration_seconds=9.0).direct(SCRIPT, scene_id="s")
    assert scene.shots[0].duration_seconds == 9.0


@pytest.mark.asyncio
async def test_default_target_is_the_phase_two_constant() -> None:
    handler, _ = _replaying("director_no_duration")
    scene = await _director(handler).direct(SCRIPT, scene_id="s")
    assert scene.shots[0].duration_seconds == DEFAULT_SHOT_DURATION_SECONDS


@pytest.mark.asyncio
async def test_leaked_dialogue_is_rejected_and_re_asked() -> None:
    """The headline test: the model puts spoken words in the visual prompt and must be corrected."""
    handler, seen = _replaying("director_dialogue_leak", "director_valid")
    scene = await _director(handler).direct(SCRIPT, scene_id="scene-001")

    assert len(seen) == 2, "the first reply should have been rejected and re-asked"
    assert len(scene.shots) == 2

    corrective = _messages(seen[1])
    assert [m["role"] for m in corrective] == ["system", "user", "assistant", "user"]
    feedback_turn = str(corrective[-1]["content"])
    assert "You never called me back" in feedback_turn
    assert "visual_prompt" in feedback_turn


@pytest.mark.asyncio
async def test_the_rejected_reply_is_echoed_back_so_the_model_sees_its_own_output() -> None:
    handler, seen = _replaying("director_dialogue_leak", "director_valid")
    await _director(handler).direct(SCRIPT, scene_id="scene-001")
    echoed = str(_messages(seen[1])[2]["content"])
    assert "You never called me back, he says" in echoed


@pytest.mark.asyncio
async def test_screen_text_directive_is_rejected_and_re_asked() -> None:
    handler, seen = _replaying("director_screen_text", "director_valid")
    await _director(handler).direct(SCRIPT, scene_id="scene-001")
    assert len(seen) == 2
    assert "screen-text-directive" in str(_messages(seen[1])[-1]["content"])


@pytest.mark.asyncio
async def test_re_ask_exhaustion_raises_director_error() -> None:
    handler, seen = _replaying("director_dialogue_leak")
    with pytest.raises(DirectorError) as excinfo:
        await _director(handler, max_reask_attempts=2).direct(SCRIPT, scene_id="s")

    assert len(seen) == 3, "one initial request plus two re-asks"
    assert excinfo.value.attempts == 3
    assert excinfo.value.last_feedback
    assert "You never called me back" in excinfo.value.last_feedback


@pytest.mark.asyncio
async def test_zero_re_asks_makes_exactly_one_request() -> None:
    handler, seen = _replaying("director_dialogue_leak")
    with pytest.raises(DirectorError):
        await _director(handler, max_reask_attempts=0).direct(SCRIPT, scene_id="s")
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_a_transport_failure_is_not_re_asked() -> None:
    """A dead endpoint is not a misunderstanding; re-asking it would be pointless."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(500, text="down")

    with pytest.raises(VllmRequestError):
        await _director(handler).direct(SCRIPT, scene_id="s")
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_an_empty_shot_list_is_rejected() -> None:
    handler, seen = _replaying("director_empty_shots")
    with pytest.raises(DirectorError):
        await _director(handler, max_reask_attempts=0).direct(SCRIPT, scene_id="s")
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_the_system_prompt_states_the_separation_rule() -> None:
    handler, seen = _replaying("director_valid")
    await _director(handler).direct(SCRIPT, scene_id="s")
    system = str(_messages(seen[0])[0]["content"])
    assert system == DIRECTOR_SYSTEM_PROMPT
    for expected in ("visual_prompt", "dialogue", "sound", "never put spoken words"):
        assert expected in system


@pytest.mark.asyncio
async def test_the_script_reaches_the_model_with_the_duration_target() -> None:
    handler, seen = _replaying("director_valid")
    await _director(handler, target_duration_seconds=10.0).direct(SCRIPT, scene_id="s")
    user = str(_messages(seen[0])[1]["content"])
    assert SCRIPT in user
    assert "10 seconds" in user


def test_negative_re_ask_budget_is_rejected() -> None:
    handler, _ = _replaying("director_valid")
    with pytest.raises(ValueError, match="max_reask_attempts"):
        _director(handler, max_reask_attempts=-1)


SCREENPLAY = "INT. LOBBY - NIGHT\n\nMarlowe steps in.\n\nMARLOWE\nYou never called me back.\n"


@pytest.mark.asyncio
async def test_a_breakdown_that_drops_script_dialogue_is_re_asked() -> None:
    """Found on the GX10: ~1 reply in 7 was schema-valid but omitted the script's only line."""
    handler, seen = _replaying("director_no_duration", "director_valid")
    scene = await _director(handler).direct(SCREENPLAY, scene_id="s")

    assert len(seen) == 2
    corrective = str(_messages(seen[1])[-1]["content"])
    assert "leaves out dialogue" in corrective
    assert "You never called me back." in corrective
    assert any(
        line.text == "You never called me back." for sh in scene.shots for line in sh.dialogue
    )


@pytest.mark.asyncio
async def test_persistently_dropped_dialogue_exhausts_the_re_ask_budget() -> None:
    handler, seen = _replaying("director_no_duration")
    with pytest.raises(DirectorError, match="leaves out dialogue"):
        await _director(handler, max_reask_attempts=1).direct(SCREENPLAY, scene_id="s")
    assert len(seen) == 2


@pytest.mark.asyncio
async def test_prose_scripts_are_not_checked_for_dialogue() -> None:
    handler, seen = _replaying("director_no_duration")
    await _director(handler).direct("Marlowe walks through the rain.", scene_id="s")
    assert len(seen) == 1


def test_a_silent_character_named_in_the_picture_is_bound() -> None:
    """Phase 11: `characters` held only speakers, so a shot showing Marlowe got no references."""
    from movie_director.stages import DraftShot

    draft = DraftShot(visual_prompt="MARLOWE pushes through the revolving door, soaked")
    shot = draft.to_shot(shot_id="s", index=0, default_duration=6.0, cast=["MARLOWE"])
    assert shot.characters == ("MARLOWE",)


def test_possessives_and_case_still_match_the_cast() -> None:
    from movie_director.stages import DraftShot

    draft = DraftShot(visual_prompt="Close-up on Marlowe's face, rain on his cheeks")
    assert draft.visible_characters(["MARLOWE"]) == ("MARLOWE",)


def test_a_shot_that_names_nobody_binds_nobody() -> None:
    from movie_director.stages import DraftShot

    draft = DraftShot(visual_prompt="Wide on the empty lobby. No characters are visible yet.")
    assert draft.visible_characters(["MARLOWE"]) == ()


def test_a_name_inside_another_word_does_not_match() -> None:
    from movie_director.stages import DraftShot

    draft = DraftShot(visual_prompt="A marlowesque figure is painted on the far wall")
    assert draft.visible_characters(["MARLOWE"]) == ()


def test_an_already_listed_character_is_not_duplicated() -> None:
    from movie_director.stages import DraftShot

    draft = DraftShot(visual_prompt="MARLOWE at the desk", characters=("Marlowe",))
    assert draft.visible_characters(["MARLOWE"]) == ("Marlowe",)


@pytest.mark.asyncio
async def test_the_scene_style_reaches_every_shot() -> None:
    import json as _json

    body = load_fixture("vllm/director_valid.json")
    content = _json.loads(body["choices"][0]["message"]["content"])
    content["style"] = "Black-and-white 1940s noir, full frame, no letterbox bars"
    body["choices"][0]["message"]["content"] = _json.dumps(content)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    scene = await _director(handler).direct(SCRIPT, scene_id="s")
    assert {shot.style for shot in scene.shots} == {
        "Black-and-white 1940s noir, full frame, no letterbox bars"
    }


def test_style_precedes_shots_in_the_schema() -> None:
    from movie_director.stages import DirectorResponse

    properties = list(DirectorResponse.model_json_schema()["properties"])
    assert properties.index("style") < properties.index("shots")


def test_a_name_inside_the_title_is_not_a_person_in_the_shot() -> None:
    """Three Deaths v2: the title text bound Jonathan's face to the title card."""
    from movie_director.stages import DraftShot

    draft = DraftShot(
        visual_prompt="Title card in silver letterpress: THREE DEATHS, ONE JONATHAN, AND ONE PIE",
        on_screen_text="THREE DEATHS, ONE JONATHAN, AND ONE PIE",
    )
    assert draft.visible_characters(["JONATHAN"]) == ()


def test_a_name_in_quotes_is_not_a_person_in_the_shot() -> None:
    from movie_director.stages import DraftShot

    draft = DraftShot(
        # Double quotes are rejected outright as quoted speech; single quotes are allowed when the
        # shot carries intended text, so they are the case that can actually reach this check.
        visual_prompt="A title card in silver letterpress, 'ONE JONATHAN' glinting",
        on_screen_text="ONE JONATHAN",
    )
    assert draft.visible_characters(["JONATHAN"]) == ()


def test_a_named_person_beside_a_title_is_still_bound() -> None:
    from movie_director.stages import DraftShot

    draft = DraftShot(
        visual_prompt="Jonathan stands beneath a card in silver letterpress",
        on_screen_text="THE DISCOVERY",
    )
    assert draft.visible_characters(["JONATHAN"]) == ("JONATHAN",)
