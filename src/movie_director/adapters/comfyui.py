"""Rendering a generator job through a local ComfyUI serving MiniMax-H3.

Phase 11 (ADR-002) replaced the "user supplies an inference script" assumption: the generator is a
*service*, and what runs as the Phase 8 subprocess is this client. It reads the job file, composes
H3's sectioned prompt, uploads the references, fills an API-format workflow template, and copies
the rendered clip to where the job asked for it.

Exit codes are part of the contract, so the subprocess harness can say what went wrong:
0 rendered, 2 bad job or template, 3 ComfyUI rejected the graph, 4 execution failed, 5 timed out.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import time
from collections.abc import Callable, Sequence
from importlib import resources
from pathlib import Path
from typing import Any, Final

import httpx

from movie_director.adapters.generator import GeneratorJob
from movie_director.adapters.h3_prompt import compose_h3_prompt

__all__ = [
    "EXIT_BAD_JOB",
    "EXIT_EXECUTION_FAILED",
    "EXIT_OK",
    "EXIT_REJECTED",
    "EXIT_TIMEOUT",
    "ComfyUIError",
    "build_workflow",
    "frames_for",
    "main",
    "render",
]

EXIT_OK: Final = 0
EXIT_BAD_JOB: Final = 2
EXIT_REJECTED: Final = 3
EXIT_EXECUTION_FAILED: Final = 4
EXIT_TIMEOUT: Final = 5

FPS: Final = 24
MAX_REF_IMAGES: Final = 9
MAX_REF_AUDIOS: Final = 3
# Node ids in the shipped template. Changing the template means changing these.
PROMPT_NODE, NOISE_NODE, SAVE_NODE = "6", "9", "15"
UNET_NODE, LORA_NODE, SCHEDULER_NODE, GUIDER_NODE = "1", "2", "8", "10"
_IMAGE_NODE_BASE, _AUDIO_NODE_BASE = 100, 200


class ComfyUIError(Exception):
    def __init__(self, exit_code: int, message: str) -> None:
        self.exit_code = exit_code
        super().__init__(message)


def frames_for(duration_seconds: float) -> int:
    """Frame count at 24 fps. ComfyUI snaps it to the model's grid itself."""
    return max(5, round(duration_seconds * FPS))


def default_template() -> dict[str, Any]:
    text = (
        resources.files("movie_director.adapters")
        .joinpath("workflows/h3_ref2va_turbo.json")
        .read_text()
    )
    template: dict[str, Any] = json.loads(text)
    return template


def build_workflow(
    template: dict[str, Any],
    job: GeneratorJob,
    *,
    image_names: Sequence[str],
    audio_names: Sequence[str],
    width: int,
    height: int,
    language: str = "English",
    ref_image_size: str = "match",
    steps: int = 4,
    turbo: bool = True,
) -> dict[str, Any]:
    """Fill the template for one job. Pure: no I/O, so it is unit-tested directly."""
    wf = copy.deepcopy(template)
    node = wf[PROMPT_NODE]["inputs"]
    node["prompt"] = compose_h3_prompt(job, language=language)
    node["width"], node["height"] = width, height
    node["length"] = frames_for(job.duration_seconds)
    # "match" is fast; "max" feeds references at a 2048px short edge for identity fidelity,
    # at several times the cost. See the Phase 11 calibration notes.
    node["ref_image_size"] = ref_image_size
    wf[SCHEDULER_NODE]["inputs"]["steps"] = steps
    if not turbo:
        # The turbo LoRA is distilled for ~4 steps; for a full-step render, sample the base model.
        for nid in (SCHEDULER_NODE, GUIDER_NODE):
            wf[nid]["inputs"]["model"] = [UNET_NODE, 0]
        wf.pop(LORA_NODE, None)
    wf[NOISE_NODE]["inputs"]["noise_seed"] = job.seed
    wf[SAVE_NODE]["inputs"]["filename_prefix"] = f"movie-director/{job.shot_id}-{job.seed}"

    for index, name in enumerate(image_names[:MAX_REF_IMAGES]):
        nid = str(_IMAGE_NODE_BASE + index)
        wf[nid] = {"class_type": "LoadImage", "inputs": {"image": name}}
        # Autogrow sockets are addressed as "<group>.<prefix><n>" in API format -- confirmed
        # against a live server; the flat "ref_image_0" form is not what ComfyUI expects.
        node[f"ref_images.ref_image_{index}"] = [nid, 0]
    for index, name in enumerate(audio_names[:MAX_REF_AUDIOS]):
        nid = str(_AUDIO_NODE_BASE + index)
        wf[nid] = {"class_type": "LoadAudio", "inputs": {"audio": name}}
        node[f"ref_audios.ref_audio_{index}"] = [nid, 0]
    return wf


def _upload(client: httpx.Client, path: Path, name: str) -> str:
    with path.open("rb") as fh:
        response = client.post(
            "/upload/image", files={"image": (name, fh)}, data={"overwrite": "true"}
        )
    response.raise_for_status()
    uploaded: str = response.json()["name"]
    return uploaded


def render(
    job: GeneratorJob,
    *,
    client: httpx.Client,
    template: dict[str, Any] | None = None,
    width: int = 864,
    height: int = 480,
    ref_image_size: str = "match",
    steps: int = 4,
    turbo: bool = True,
    timeout_seconds: float = 1800.0,
    poll_seconds: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
) -> Path:
    """Submit, wait, and copy the clip to `job.output_path`. Raises `ComfyUIError`."""
    prefix = f"md-{job.shot_id}-{job.seed}"
    images = [
        _upload(client, p, f"{prefix}-ref{i}{p.suffix}") for i, p in enumerate(job.reference_images)
    ]
    voices = [
        _upload(client, line.voice_clip, f"{prefix}-voice{i}{line.voice_clip.suffix}")
        for i, line in enumerate(
            {line.character: line for line in job.dialogue if line.voice_clip}.values()
        )
        if line.voice_clip is not None
    ]

    workflow = build_workflow(
        template or default_template(),
        job,
        image_names=images,
        audio_names=voices,
        width=width,
        height=height,
        ref_image_size=ref_image_size,
        steps=steps,
        turbo=turbo,
    )
    response = client.post("/prompt", json={"prompt": workflow, "client_id": "movie-director"})
    body = response.json()
    if response.status_code != 200 or body.get("node_errors"):
        detail = json.dumps(body.get("node_errors") or body.get("error"))[:2000]
        raise ComfyUIError(EXIT_REJECTED, f"ComfyUI rejected the workflow: {detail}")
    prompt_id = body["prompt_id"]

    deadline = time.monotonic() + timeout_seconds
    while True:
        entry = client.get(f"/history/{prompt_id}").json().get(prompt_id)
        if entry:
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                raise ComfyUIError(
                    EXIT_EXECUTION_FAILED,
                    f"execution failed: {json.dumps(status.get('messages'))[-2000:]}",
                )
            if status.get("completed"):
                break
        if time.monotonic() >= deadline:
            raise ComfyUIError(EXIT_TIMEOUT, f"no result after {timeout_seconds:g}s")
        sleep(poll_seconds)

    outputs = entry.get("outputs", {}).get(SAVE_NODE, {})
    files = outputs.get("images") or outputs.get("videos") or []
    if not files:
        raise ComfyUIError(EXIT_EXECUTION_FAILED, "the save node reported no output file")
    produced = files[0]
    clip = client.get(
        "/view",
        params={
            "filename": produced["filename"],
            "subfolder": produced.get("subfolder", ""),
            "type": produced.get("type", "output"),
        },
    )
    clip.raise_for_status()
    job.output_path.parent.mkdir(parents=True, exist_ok=True)
    job.output_path.write_bytes(clip.content)
    return job.output_path


def main(argv: Sequence[str] | None = None) -> int:
    """`python -m movie_director.adapters.comfyui <job.json>`."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: h3_comfyui <job.json>", file=sys.stderr)
        return EXIT_BAD_JOB
    try:
        job = GeneratorJob.model_validate_json(Path(args[0]).read_text())
    except (OSError, ValueError) as exc:
        print(f"bad job file: {exc}", file=sys.stderr)
        return EXIT_BAD_JOB

    base_url = os.environ.get("MOVIE_DIRECTOR_COMFYUI_URL", "http://127.0.0.1:8188")
    width = int(os.environ.get("MOVIE_DIRECTOR_H3_WIDTH", "864"))
    height = int(os.environ.get("MOVIE_DIRECTOR_H3_HEIGHT", "480"))
    ref_size = os.environ.get("MOVIE_DIRECTOR_H3_REF_SIZE", "match")
    steps = int(os.environ.get("MOVIE_DIRECTOR_H3_STEPS", "4"))
    turbo = os.environ.get("MOVIE_DIRECTOR_H3_TURBO", "1") not in ("0", "false", "no")
    try:
        with httpx.Client(base_url=base_url, timeout=120.0) as client:
            path = render(
                job,
                client=client,
                width=width,
                height=height,
                ref_image_size=ref_size,
                steps=steps,
                turbo=turbo,
            )
    except ComfyUIError as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code
    except httpx.HTTPError as exc:
        print(f"could not talk to ComfyUI at {base_url}: {exc}", file=sys.stderr)
        return EXIT_EXECUTION_FAILED
    print(f"wrote {path}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
