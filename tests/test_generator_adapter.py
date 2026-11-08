"""The subprocess renderer, spawning a real interpreter running a real fake script.

Same philosophy as the Phase 5 transport tests: the actual `create_subprocess_exec` code runs,
rather than a stand-in for it.
"""

import asyncio
import json
import sys
from pathlib import Path

import pytest

from movie_director.adapters.errors import (
    GeneratorExitError,
    GeneratorOutputError,
    GeneratorTimeoutError,
)
from movie_director.adapters.generator import (
    DEFAULT_NEGATIVE_PROMPT,
    GeneratorJob,
    SubprocessRenderer,
    build_job,
)
from movie_director.config import GeneratorSettings
from movie_director.pipeline import ShotContext
from movie_director.schemas import (
    AssetKind,
    DialogueLine,
    ResolvedAsset,
    Shot,
    SoundCue,
)
from movie_director.storage import RunLayout

FAKE_SCRIPT = Path(__file__).parent / "fixtures" / "fake_inference.py"
PROMPT = "Close on Marlowe in the doorway, rain on his shoulders, jaw tight as he speaks"
LINE = "You never called me back."


def _settings(timeout: float = 30.0) -> GeneratorSettings:
    return GeneratorSettings(
        script_path=FAKE_SCRIPT,
        python_executable=Path(sys.executable),
        model_id="fake-video-model",
        timeout_seconds=timeout,
    )


def _context(tmp_path: Path, prompt: str = PROMPT) -> ShotContext:
    shot = Shot(
        id="scene-001-shot-000",
        index=0,
        visual_prompt=prompt,
        dialogue=(DialogueLine(character="Marlowe", text=LINE),),
        sound=(SoundCue(description="rain drumming on the awning"),),
        characters=("Marlowe",),
    )
    image = tmp_path / "marlowe.png"
    image.write_bytes(b"png")
    voice = tmp_path / "marlowe.wav"
    voice.write_bytes(b"wav")
    return ShotContext(shot=shot, seed=42).with_artifacts(
        assets=(
            ResolvedAsset(
                character="Marlowe", kind=AssetKind.REFERENCE_IMAGE, path=image, digest="sha256:a"
            ),
            ResolvedAsset(
                character="Marlowe", kind=AssetKind.VOICE_CLIP, path=voice, digest="sha256:b"
            ),
        )
    )


def _renderer(tmp_path: Path, timeout: float = 30.0) -> tuple[SubprocessRenderer, RunLayout]:
    layout = RunLayout(output_root=tmp_path / "out", run_id="run-1")
    return SubprocessRenderer(_settings(timeout), layout), layout


async def _render(tmp_path: Path, prompt: str = PROMPT, timeout_seconds: float = 30.0) -> Path:
    renderer, layout = _renderer(tmp_path, timeout_seconds)
    ctx = _context(tmp_path, prompt)
    job = build_job(
        ctx, model_id="fake-video-model", output_path=layout.clip_path(ctx.shot.id, ctx.seed)
    )
    return await renderer.render(job)


@pytest.mark.asyncio
async def test_a_successful_render_writes_the_clip(tmp_path: Path) -> None:
    clip = await _render(tmp_path)
    assert clip.is_file()
    assert json.loads(clip.read_text())["fake_clip"] is True


@pytest.mark.asyncio
async def test_the_job_file_lands_beside_the_clip_and_round_trips(tmp_path: Path) -> None:
    clip = await _render(tmp_path)
    job_file = clip.parent / "job.json"
    assert job_file.is_file()
    assert GeneratorJob.model_validate_json(job_file.read_text()).seed == 42


@pytest.mark.asyncio
async def test_dialogue_never_appears_in_the_visual_prompt_field(tmp_path: Path) -> None:
    """The separation survives all the way to the process boundary."""
    clip = await _render(tmp_path)
    payload = json.loads(clip.read_text())
    assert LINE not in payload["visual_prompt"]
    assert payload["dialogue"][0]["text"] == LINE
    assert payload["dialogue"][0]["character"] == "Marlowe"


@pytest.mark.asyncio
async def test_sound_cues_travel_in_their_own_field(tmp_path: Path) -> None:
    payload = json.loads((await _render(tmp_path)).read_text())
    assert payload["sound"][0]["description"] == "rain drumming on the awning"
    assert "rain drumming" not in payload["visual_prompt"]


@pytest.mark.asyncio
async def test_the_negative_prompt_suppresses_on_screen_text(tmp_path: Path) -> None:
    payload = json.loads((await _render(tmp_path)).read_text())
    for term in ("subtitles", "captions", "on-screen text", "watermark"):
        assert term in payload["negative_prompt"]


@pytest.mark.asyncio
async def test_the_seed_reaches_the_script_unchanged(tmp_path: Path) -> None:
    assert json.loads((await _render(tmp_path)).read_text())["seed"] == 42


@pytest.mark.asyncio
async def test_reference_images_and_voice_clips_reach_the_script(tmp_path: Path) -> None:
    clip = await _render(tmp_path)
    payload = json.loads(clip.read_text())
    assert payload["reference_images"] == [str(tmp_path / "marlowe.png")]
    job = GeneratorJob.model_validate_json((clip.parent / "job.json").read_text())
    assert job.dialogue[0].voice_clip == tmp_path / "marlowe.wav"


@pytest.mark.asyncio
async def test_a_non_zero_exit_raises_with_stderr(tmp_path: Path) -> None:
    with pytest.raises(GeneratorExitError) as excinfo:
        await _render(tmp_path, prompt=f"{PROMPT} __FAIL__")
    assert excinfo.value.returncode == 3
    assert "CUDA out of memory" in excinfo.value.stderr
    assert "CUDA out of memory" in str(excinfo.value)


@pytest.mark.asyncio
async def test_a_clean_exit_with_no_output_raises(tmp_path: Path) -> None:
    with pytest.raises(GeneratorOutputError, match="produced no file"):
        await _render(tmp_path, prompt=f"{PROMPT} __NOWRITE__")


@pytest.mark.asyncio
async def test_exceeding_the_timeout_raises_and_kills_the_process(tmp_path: Path) -> None:
    with pytest.raises(GeneratorTimeoutError, match="was killed"):
        await _render(tmp_path, prompt=f"{PROMPT} __HANG__", timeout_seconds=0.3)


@pytest.mark.asyncio
async def test_the_command_is_a_fixed_argv_with_no_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prompt text reaches the process through a file; there is nothing to escape."""
    recorded: list[tuple[str, ...]] = []
    original = asyncio.create_subprocess_exec

    async def capturing(*args: str, **kwargs: object) -> asyncio.subprocess.Process:
        recorded.append(tuple(args))
        return await original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", capturing)
    await _render(tmp_path)

    assert len(recorded) == 1
    argv = recorded[0]
    assert len(argv) == 3
    assert argv[0] == sys.executable
    assert argv[1] == str(FAKE_SCRIPT)
    assert argv[2].endswith("job.json")


def test_build_job_uses_the_default_negative_prompt(tmp_path: Path) -> None:
    ctx = _context(tmp_path)
    job = build_job(ctx, model_id="m", output_path=tmp_path / "clip.mp4")
    assert job.negative_prompt == DEFAULT_NEGATIVE_PROMPT


def test_build_job_matches_each_speaker_to_their_voice_clip(tmp_path: Path) -> None:
    ctx = _context(tmp_path)
    job = build_job(ctx, model_id="m", output_path=tmp_path / "clip.mp4")
    assert job.dialogue[0].voice_clip is not None
    assert job.dialogue[0].voice_clip.name == "marlowe.wav"


def test_build_job_records_whose_each_reference_is(tmp_path: Path) -> None:
    """The prompt numbers references to say which face is whom, so the owners must follow the
    images exactly -- characters first, then the setting."""
    ctx = _context(tmp_path)
    office = tmp_path / "office.jpg"
    office.write_bytes(b"jpg")
    setting = ResolvedAsset(
        character="scene", kind=AssetKind.SCENE_REFERENCE, path=office, digest="sha256:c"
    )
    ctx = ctx.with_artifacts(assets=(setting, *ctx.assets))
    job = build_job(ctx, model_id="m", output_path=tmp_path / "clip.mp4")
    assert [p.name for p in job.reference_images] == ["marlowe.png", "office.jpg"]
    assert job.reference_owners == ("Marlowe", "")


def test_every_character_gets_a_reference_slot_before_anyone_gets_a_second(tmp_path: Path) -> None:
    """With the model capped at nine pictures, one character with many images could leave
    another with no face -- and the prompt would count one person in a two-person shot."""
    ctx = _context(tmp_path)

    def image(owner: str, n: int) -> ResolvedAsset:
        path = tmp_path / f"{owner}-{n}.png"
        path.write_bytes(b"png")
        return ResolvedAsset(
            character=owner, kind=AssetKind.REFERENCE_IMAGE, path=path, digest=f"sha256:{owner}{n}"
        )

    many = tuple(image("Marlowe", n) for n in range(9))
    ctx = ctx.with_artifacts(assets=(*many, image("Vivian", 0)))
    job = build_job(ctx, model_id="m", output_path=tmp_path / "clip.mp4")
    assert job.reference_owners[:2] == ("Marlowe", "Vivian")
