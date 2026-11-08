"""The ComfyUI client, against a fake ComfyUI over httpx.MockTransport."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from movie_director.adapters.comfyui import (
    EXIT_BAD_JOB,
    EXIT_EXECUTION_FAILED,
    EXIT_REJECTED,
    EXIT_TIMEOUT,
    ComfyUIError,
    build_workflow,
    default_template,
    frames_for,
    render,
)
from movie_director.adapters.generator import GeneratorJob, JobDialogueLine

CLIP = b"\x00\x00\x00 ftypisom fake mp4"


def _job(tmp_path: Path, **overrides: object) -> GeneratorJob:
    image = tmp_path / "marlowe.png"
    image.write_bytes(b"png")
    voice = tmp_path / "marlowe.wav"
    voice.write_bytes(b"wav")
    base: dict[str, object] = {
        "shot_id": "scene-shot-000",
        "attempt": 1,
        "seed": 42,
        "model_id": "m",
        "duration_seconds": 12.0,
        "visual_prompt": "Close on Marlowe in the doorway",
        "dialogue": (
            JobDialogueLine(character="Marlowe", text="You never called.", voice_clip=voice),
        ),
        "reference_images": (image,),
        "output_path": tmp_path / "out" / "clip.mp4",
    }
    return GeneratorJob.model_validate(base | overrides)


class FakeComfy:
    """Records what it was sent; answers like ComfyUI does."""

    def __init__(
        self,
        *,
        reject: bool = False,
        fail: bool = False,
        pending_polls: int = 1,
        never_finish: bool = False,
    ) -> None:
        self.reject, self.fail = reject, fail
        self.pending_polls, self.never_finish = pending_polls, never_finish
        self.uploads: list[str] = []
        self.submitted: dict[str, Any] = {}
        self.polls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/upload/image":
            name = request.content.split(b'filename="')[1].split(b'"')[0].decode()
            self.uploads.append(name)
            return httpx.Response(200, json={"name": name, "subfolder": "", "type": "input"})
        if path == "/prompt":
            if self.reject:
                return httpx.Response(
                    400,
                    json={
                        "error": {"type": "prompt_outputs_failed_validation"},
                        "node_errors": {"6": {"errors": [{"message": "bad"}]}},
                    },
                )
            self.submitted = json.loads(request.content)["prompt"]
            return httpx.Response(200, json={"prompt_id": "p1", "number": 1})
        if path == "/history/p1":
            self.polls += 1
            if self.never_finish or self.polls <= self.pending_polls:
                return httpx.Response(200, json={})
            status = {
                "status_str": "error" if self.fail else "success",
                "completed": not self.fail,
                "messages": [["execution_error", {}]],
            }
            outputs = (
                {}
                if self.fail
                else {
                    "15": {
                        "images": [
                            {
                                "filename": "take_00001_.mp4",
                                "subfolder": "movie-director",
                                "type": "output",
                            }
                        ]
                    }
                }
            )
            return httpx.Response(200, json={"p1": {"status": status, "outputs": outputs}})
        if path == "/view":
            assert request.url.params["filename"] == "take_00001_.mp4"
            return httpx.Response(200, content=CLIP)
        return httpx.Response(404)


def _client(fake: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(base_url="http://comfy.test", transport=httpx.MockTransport(fake))


def _render(tmp_path: Path, fake: FakeComfy, *, timeout_seconds: float = 1800.0) -> Path:
    return render(
        _job(tmp_path),
        client=_client(fake),
        sleep=lambda _s: None,
        timeout_seconds=timeout_seconds,
    )


def test_a_successful_render_writes_the_clip_where_the_job_asked(tmp_path: Path) -> None:
    fake = FakeComfy()
    path = _render(tmp_path, fake)
    assert path == tmp_path / "out" / "clip.mp4"
    assert path.read_bytes() == CLIP


def test_references_are_uploaded_and_wired_into_autogrow_sockets(tmp_path: Path) -> None:
    fake = FakeComfy()
    _render(tmp_path, fake)
    assert len(fake.uploads) == 2
    node = fake.submitted["6"]["inputs"]
    assert fake.submitted[node["ref_images.ref_image_0"][0]]["class_type"] == "LoadImage"
    assert fake.submitted[node["ref_audios.ref_audio_0"][0]]["class_type"] == "LoadAudio"


def test_the_submitted_prompt_is_the_composed_h3_prompt(tmp_path: Path) -> None:
    fake = FakeComfy()
    _render(tmp_path, fake)
    prompt = fake.submitted["6"]["inputs"]["prompt"]
    assert prompt.startswith("integrated_multimodal_description: [Shot 1]")
    assert "<d>[English] You never called.</d>" in prompt


def test_seed_and_length_come_from_the_job(tmp_path: Path) -> None:
    fake = FakeComfy()
    _render(tmp_path, fake)
    assert fake.submitted["9"]["inputs"]["noise_seed"] == 42
    assert fake.submitted["6"]["inputs"]["length"] == 288


def test_an_incomplete_history_entry_keeps_polling(tmp_path: Path) -> None:
    fake = FakeComfy(pending_polls=3)
    _render(tmp_path, fake)
    assert fake.polls == 4


def test_a_rejected_graph_raises_with_the_rejected_code(tmp_path: Path) -> None:
    with pytest.raises(ComfyUIError) as excinfo:
        _render(tmp_path, FakeComfy(reject=True))
    assert excinfo.value.exit_code == EXIT_REJECTED


def test_a_failed_execution_raises_with_its_own_code(tmp_path: Path) -> None:
    with pytest.raises(ComfyUIError) as excinfo:
        _render(tmp_path, FakeComfy(fail=True))
    assert excinfo.value.exit_code == EXIT_EXECUTION_FAILED


def test_a_render_that_never_finishes_times_out(tmp_path: Path) -> None:
    with pytest.raises(ComfyUIError) as excinfo:
        _render(tmp_path, FakeComfy(never_finish=True), timeout_seconds=0.0)
    assert excinfo.value.exit_code == EXIT_TIMEOUT


def test_build_workflow_caps_references_at_the_model_limits(tmp_path: Path) -> None:
    wf = build_workflow(
        default_template(),
        _job(tmp_path),
        image_names=[f"i{n}.png" for n in range(12)],
        audio_names=[f"a{n}.wav" for n in range(5)],
        width=864,
        height=480,
    )
    keys = wf["6"]["inputs"]
    assert sum(k.startswith("ref_images.") for k in keys) == 9
    assert sum(k.startswith("ref_audios.") for k in keys) == 3


def test_build_workflow_does_not_mutate_the_template(tmp_path: Path) -> None:
    template = default_template()
    before = json.dumps(template, sort_keys=True)
    build_workflow(
        template, _job(tmp_path), image_names=["a.png"], audio_names=[], width=864, height=480
    )
    assert json.dumps(template, sort_keys=True) == before


def test_frames_are_counted_at_24_fps() -> None:
    assert frames_for(12.0) == 288
    assert frames_for(0.01) == 5


def test_main_rejects_a_bad_job_file(tmp_path: Path) -> None:
    from movie_director.adapters.comfyui import main

    bad = tmp_path / "job.json"
    bad.write_text("{not json")
    assert main([str(bad)]) == EXIT_BAD_JOB
    assert main([]) == EXIT_BAD_JOB


def test_ref_image_size_is_configurable(tmp_path: Path) -> None:
    wf = build_workflow(
        default_template(),
        _job(tmp_path),
        image_names=[],
        audio_names=[],
        width=864,
        height=480,
        ref_image_size="max",
    )
    assert wf["6"]["inputs"]["ref_image_size"] == "max"


def test_steps_are_configurable(tmp_path: Path) -> None:
    wf = build_workflow(
        default_template(),
        _job(tmp_path),
        image_names=[],
        audio_names=[],
        width=864,
        height=480,
        steps=10,
    )
    assert wf["8"]["inputs"]["steps"] == 10


def test_without_turbo_the_lora_is_bypassed_entirely(tmp_path: Path) -> None:
    wf = build_workflow(
        default_template(),
        _job(tmp_path),
        image_names=[],
        audio_names=[],
        width=864,
        height=480,
        steps=10,
        turbo=False,
    )
    assert "2" not in wf, "the LoRA loader must not remain as a dangling node"
    assert wf["8"]["inputs"]["model"] == ["1", 0]
    assert wf["10"]["inputs"]["model"] == ["1", 0]


def test_turbo_is_the_default(tmp_path: Path) -> None:
    wf = build_workflow(
        default_template(), _job(tmp_path), image_names=[], audio_names=[], width=864, height=480
    )
    assert wf["8"]["inputs"]["model"] == ["2", 0]
    assert wf["8"]["inputs"]["steps"] == 4
