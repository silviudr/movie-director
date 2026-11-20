"""The Asset Manager as a pipeline stage, including its behaviour inside the Phase 3 runner."""

from pathlib import Path

import pytest

from movie_director.pipeline import Pipeline, ShotContext, StageState
from movie_director.schemas import AssetKind, DialogueLine, Shot
from movie_director.stages import AssetLibrary, AssetManagerStage, AssetResolutionError
from tests.stubs import EvaluatingStage, GeneratingStage

PROMPT = "Close on Marlowe in the doorway, rain on his shoulders"


def _shot(
    shot_id: str = "s0",
    index: int = 0,
    *,
    characters: tuple[str, ...] = ("Marlowe",),
    speaks: bool = True,
) -> Shot:
    dialogue = (
        (DialogueLine(character=characters[0], text="You never called me back."),)
        if speaks and characters
        else ()
    )
    return Shot(
        id=shot_id, index=index, visual_prompt=PROMPT, dialogue=dialogue, characters=characters
    )


def _stage(asset_tree: Path) -> AssetManagerStage:
    return AssetManagerStage(AssetLibrary(asset_tree))


@pytest.mark.asyncio
async def test_a_speaking_character_gets_image_and_voice_digests(asset_tree: Path) -> None:
    ctx = await _stage(asset_tree).run(ShotContext(shot=_shot()))

    kinds = {a.kind for a in ctx.assets}
    assert kinds == {AssetKind.REFERENCE_IMAGE, AssetKind.VOICE_CLIP}
    assert len(ctx.asset_digests) == len(ctx.assets)
    assert all(d.startswith("sha256:") for d in ctx.asset_digests.values())


@pytest.mark.asyncio
async def test_digest_keys_are_readable(asset_tree: Path) -> None:
    """These end up in Take provenance and get read by a person debugging character drift."""
    ctx = await _stage(asset_tree).run(ShotContext(shot=_shot()))
    assert "reference_image:marlowe:marlowe-01.png" in ctx.asset_digests
    assert "voice_clip:marlowe:marlowe-voice.wav" in ctx.asset_digests


@pytest.mark.asyncio
async def test_a_silent_character_needs_no_voice_clip(asset_tree: Path) -> None:
    """Dr. Evelyn Watts has no voice recording, and standing in the background is fine."""
    shot = _shot(characters=("Dr. Evelyn Watts",), speaks=False)
    ctx = await _stage(asset_tree).run(ShotContext(shot=shot))
    assert {a.kind for a in ctx.assets} == {AssetKind.REFERENCE_IMAGE}


@pytest.mark.asyncio
async def test_the_same_character_speaking_does_require_a_voice_clip(asset_tree: Path) -> None:
    shot = _shot(characters=("Dr. Evelyn Watts",), speaks=True)
    with pytest.raises(AssetResolutionError, match="speaks in this shot"):
        await _stage(asset_tree).run(ShotContext(shot=shot))


@pytest.mark.asyncio
async def test_a_shot_with_no_characters_succeeds_attaching_nothing(asset_tree: Path) -> None:
    shot = Shot(id="s0", index=0, visual_prompt="Wide on the empty pier at dawn")
    ctx = await _stage(asset_tree).run(ShotContext(shot=shot))
    assert ctx.assets == ()
    assert ctx.asset_digests == {}


@pytest.mark.asyncio
async def test_an_unknown_character_raises_naming_them(asset_tree: Path) -> None:
    shot = _shot(characters=("Nobody At All",), speaks=False)
    with pytest.raises(AssetResolutionError, match="Nobody At All"):
        await _stage(asset_tree).run(ShotContext(shot=shot))


@pytest.mark.asyncio
async def test_several_characters_all_resolve(asset_tree: Path) -> None:
    shot = Shot(
        id="s0",
        index=0,
        visual_prompt=PROMPT,
        dialogue=(DialogueLine(character="Marlowe", text="Take a seat."),),
        characters=("Marlowe", "Dr. Evelyn Watts"),
    )
    ctx = await _stage(asset_tree).run(ShotContext(shot=shot))
    assert {a.character for a in ctx.assets} == {"Marlowe", "Dr. Evelyn Watts"}


@pytest.mark.asyncio
async def test_assets_survive_a_retry(asset_tree: Path) -> None:
    """A retry reseeds a render; it does not rebind references."""
    ctx = await _stage(asset_tree).run(ShotContext(shot=_shot()))
    retried = ctx.begin_attempt(2, 999)
    assert retried.assets == ctx.assets
    assert retried.asset_digests == ctx.asset_digests


def _pipeline(asset_tree: Path) -> Pipeline:
    return Pipeline(
        (
            _stage(asset_tree),
            GeneratingStage("generator", StageState.GENERATING, exclusive=True, retry_entry=True),
            EvaluatingStage("evaluator", StageState.EVALUATING),
        ),
        max_concurrent_shots=3,
    )


@pytest.mark.asyncio
async def test_through_the_runner_a_resolvable_shot_is_accepted(asset_tree: Path) -> None:
    ctx = await _pipeline(asset_tree).run_shot(_shot(), base_seed=42)
    assert ctx.state is StageState.ACCEPTED
    assert ctx.take is not None
    assert ctx.take.asset_digests == ctx.asset_digests


@pytest.mark.asyncio
async def test_through_the_runner_a_missing_asset_fails_only_that_shot(asset_tree: Path) -> None:
    """The Phase 3 failure policy, proven end to end."""
    shots = [
        _shot("s0", 0),
        _shot("s1", 1, characters=("Ghost Character",), speaks=False),
        _shot("s2", 2),
    ]
    report = await _pipeline(asset_tree).run(shots)

    assert report.total == 3
    assert [c.shot.id for c in report.accepted] == ["s0", "s2"]
    assert [c.shot.id for c in report.failed] == ["s1"]
    detail = report.failed[0].history[-1].detail
    assert "assets" in detail
    assert "Ghost Character" in detail


@pytest.mark.asyncio
async def test_a_voice_over_speaker_needs_no_face(asset_tree: Path) -> None:
    """Cael narrates from nowhere: no reference image exists, and none is needed."""
    shot = Shot(
        id="s0",
        index=0,
        visual_prompt="The office light cools into a spectral glow; papers float in the air",
        dialogue=(DialogueLine(character="Cael", text="Some ask to be heard.", voice_over=True),),
        characters=("Cael",),
    )
    ctx = await AssetManagerStage(AssetLibrary(asset_tree), require_voice_clips=False).run(
        ShotContext(shot=shot)
    )
    assert [a for a in ctx.assets if a.character == "Cael"] == []


@pytest.mark.asyncio
async def test_relaxed_voice_policy_renders_a_speaker_without_a_clip(asset_tree: Path) -> None:
    shot = _shot(characters=("Dr. Evelyn Watts",), speaks=True)
    ctx = await AssetManagerStage(AssetLibrary(asset_tree), require_voice_clips=False).run(
        ShotContext(shot=shot)
    )
    assert {a.kind for a in ctx.assets} == {AssetKind.REFERENCE_IMAGE}


@pytest.mark.asyncio
async def test_scene_references_are_bound_after_the_characters(asset_tree: Path) -> None:
    scene = asset_tree / "scene"
    scene.mkdir()
    (scene / "office.jpg").write_bytes(b"\xff\xd8 office")
    (scene / "teacup.jpg").write_bytes(b"\xff\xd8 cup")
    ctx = await _stage(asset_tree).run(ShotContext(shot=_shot()))
    kinds = [a.kind for a in ctx.assets if a.kind is not AssetKind.VOICE_CLIP]
    assert kinds == [AssetKind.REFERENCE_IMAGE] * 2 + [AssetKind.SCENE_REFERENCE] * 2
    assert "scene_reference:scene:office.jpg" in ctx.asset_digests


@pytest.mark.asyncio
async def test_an_off_screen_speaker_sends_a_voice_but_no_face(asset_tree: Path) -> None:
    """Marlowe talks over an insert shot of folders. His face must not reach the video model,
    which puts every face it is given into the frame."""
    shot = Shot(
        id="s0",
        index=0,
        visual_prompt="Insert: colour-coded folders, a slow track across the tabs",
        dialogue=(DialogueLine(character="Marlowe", text="What is all that?", voice_over=True),),
        characters=("Marlowe",),
    )
    ctx = await _stage(asset_tree).run(ShotContext(shot=shot))
    assert {a.kind for a in ctx.assets if a.character == "Marlowe"} == {AssetKind.VOICE_CLIP}


@pytest.mark.asyncio
async def test_a_named_voice_only_character_never_blocks_the_shot(asset_tree: Path) -> None:
    """Episode 1 part 6: "Cael is not visible, but his presence is implied" named Cael, and the
    shot failed because a voice-only character has no face."""
    shot = Shot(
        id="s0",
        index=0,
        visual_prompt="Two-shot of Marlowe; Cael is not visible, but his presence is implied",
        dialogue=(
            DialogueLine(character="Marlowe", text="Is everything stable now?"),
            DialogueLine(character="Cael", text="If you would only know.", voice_over=True),
        ),
        characters=("Marlowe", "Cael"),
    )
    ctx = await AssetManagerStage(AssetLibrary(asset_tree), require_voice_clips=False).run(
        ShotContext(shot=shot)
    )
    assert [a for a in ctx.assets if a.character == "Cael"] == []
