# movie-director

A local-first, autonomous video generation pipeline: raw script text in, a finished,
audio-synchronised reel out — produced entirely on your own hardware.

The pipeline is the product. A Director model slices a script into fixed-length shots, an Asset
Manager binds character references and voice clips to each one, a video model renders them, an
Evaluator checks continuity and reseeds failures, and ffmpeg normalises and stitches the result.

> **Status: Phase 11 of 12.** The pipeline runs end to end on real hardware — an NVIDIA GB10
> serving an NVFP4 language/vision model through vLLM and MiniMax-H3 NVFP4 through ComfyUI —
> producing a reel with synchronised speech from script text. Output quality still needs
> calibration; see the Phase 11 spec. The reference deployment is in `deploy/`.

## Requirements

- Python 3.12+
- ffmpeg on `PATH` (not yet used, required from Phase 9)

A GPU is **not** required to develop or test. The whole pipeline is built and verified against
mocked model adapters through Phase 10; real weights are first loaded in Phase 11.

## Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

`uv` is the recommended workflow, but nothing here requires it — plain `pip` is supported.

## Checks

```bash
pytest          # tests (GPU-marked tests deselected by default)
ruff check .    # lint
ruff format --check .
mypy            # strict, covers the package and the tests
```

The suite needs no GPU, no network and no ffmpeg: model calls go through a fake HTTP transport,
and ffmpeg and the video generator are stand-in scripts under `tests/fixtures/`.

## Running it

```bash
movie-director preflight                        # check binaries, scripts and endpoints
movie-director run --script script.txt          # film it
movie-director inspect --run-id <id>            # what happened, take by take
```

Configuration is layered: explicit arguments beat environment variables, which beat a TOML file,
which beats the defaults. The file is found at `$MOVIE_DIRECTOR_CONFIG`, else `./movie-director.toml`.

```toml
[paths]
asset_root = "assets"
output_root = "output"

[vllm.director]
base_url = "http://localhost:8000/v1"
model_id = "Qwen/Qwen2.5-72B-Instruct"

[generator]
script_path = "scripts/generate_video.py"
model_id = "MiniMax-H3"

[pipeline]
shot_duration_seconds = 12.0
max_attempts = 3
max_concurrent_shots = 2
```

### Character assets

Reference material lives in a directory per character. A reference image is always required; a
voice clip is required only for characters who speak.

```
assets/characters/marlowe/marlowe-01.png
assets/characters/marlowe/marlowe-voice.wav
assets/characters/dr-evelyn-watts/evelyn.jpg
```

### What a run leaves behind

```
output/runs/<run-id>/
  shots/<shot-id>/takes/<seed>/
    job.json         what was sent to the generator
    clip.mp4         what came back
    take.json        seed, model id, resolved prompt, asset digests
    evaluation.json  the verdict, per criterion
    keyframes/       the frames the evaluator looked at
  normalised/        loudness-corrected clips, in shot order
  reel.mp4           the finished cut
```

`--resume` reuses any take already accepted in that run directory, so a crash costs you nothing
but the shots that had not finished. There is no state file: the artefacts are the state.

### Trying it without any models

Point the config at the stand-ins in `tests/fixtures/` and a run completes with no GPU, no network
and no ffmpeg — the same path the test suite exercises. See `tests/test_cli.py` for a worked
example.

## How this project is built

Spec-driven. Read these before changing anything:

| File | What it holds |
|---|---|
| [`specs/mission.md`](specs/mission.md) | Purpose, audience, and the five principles every phase is checked against |
| [`specs/tech-stack.md`](specs/tech-stack.md) | Pinned stack, stage-to-model map, ADR-001, and known gaps |
| [`specs/roadmap.md`](specs/roadmap.md) | The twelve phases, in order |
| [`specs/<date>-phase-N-*/`](specs/) | Per-phase requirements, plan, and validation criteria |
| [`backlog/`](backlog/) | Questions deliberately left open, each with a decision trigger |

## Licence

MIT — see [`LICENSE`](LICENSE).
