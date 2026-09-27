"""One complete run on real hardware: script text to an assembled reel with native audio."""

import json
import subprocess

import pytest

from movie_director.composition import run_script
from movie_director.config import Settings
from movie_director.schemas import Take
from movie_director.storage import RunLayout, new_run_id

pytestmark = pytest.mark.gpu


def _streams(path: str) -> set[str]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", path],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {s["codec_type"] for s in json.loads(out)["streams"]}


@pytest.mark.asyncio
async def test_script_to_reel_on_real_hardware(gpu_settings: Settings, sample_script: str) -> None:
    run_id = f"gpu-{new_run_id()}"
    summary = await run_script(gpu_settings, sample_script, run_id=run_id, base_seed=20260926)

    assert summary.reel_path is not None, f"no reel; failed shots: {summary.failed}"
    # A reel existing is not enough: in one calibration run it held a single shot of three.
    kept = len(summary.accepted) + len(summary.resumed)
    assert kept * 3 >= summary.total_shots * 2, (
        f"only {kept}/{summary.total_shots} shots reached the reel; failed: {summary.failed}"
    )
    assert summary.reel_path.is_file()
    assert {"video", "audio"} <= _streams(str(summary.reel_path))

    layout = RunLayout(output_root=gpu_settings.paths.output_root, run_id=run_id)
    sidecars = sorted(layout.run_dir.glob("shots/*/takes/*/take.json"))
    assert sidecars
    take = Take.model_validate_json(sidecars[0].read_text())
    assert take.model_id == gpu_settings.generator.model_id
    assert "NVFP4" in take.model_id, "the quantisation must be part of the recorded identity"
