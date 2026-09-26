"""The real Director against a real vLLM: the first time `response_format: json_schema` meets a
server rather than a fake transport."""

import pytest

from movie_director.adapters import VllmClient
from movie_director.config import Settings
from movie_director.schemas import find_violations
from movie_director.stages import Director

pytestmark = pytest.mark.gpu


@pytest.mark.asyncio
async def test_the_director_breaks_a_real_script_into_valid_shots(
    gpu_settings: Settings, sample_script: str
) -> None:
    async with VllmClient("director", gpu_settings.vllm.director) as client:
        scene = await Director(
            client, target_duration_seconds=gpu_settings.pipeline.shot_duration_seconds
        ).direct(sample_script, scene_id="gpu-director")

    assert scene.shots, "the director returned no shots"
    assert [s.index for s in scene.shots] == list(range(len(scene.shots)))
    spoken = [line.text for shot in scene.shots for line in shot.dialogue]
    assert any("called me back" in text.lower() for text in spoken), spoken
    for shot in scene.shots:
        assert find_violations(shot.visual_prompt) == [], shot.visual_prompt
        # A screenplay's `MARLOWE` is as valid as `Marlowe`: the Asset Manager slugifies names, so
        # both resolve to characters/marlowe/. What matters is that every speaker is listed.
        listed = {c.casefold() for c in shot.characters}
        assert all(line.character.casefold() in listed for line in shot.dialogue)
        if shot.dialogue:
            assert "marlowe" in listed
