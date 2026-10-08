# movie-director

A local-first, autonomous video generation pipeline: raw script text in, a finished,
audio-synchronised reel out — produced entirely on your own hardware.

The pipeline is the product. A Director model slices a script into fixed-length shots, an Asset
Manager binds character references and voice clips to each one, a video model renders them, an
Evaluator checks continuity and reseeds failures, and ffmpeg normalises and stitches the result.

> **Status: Phase 11 of 12.** The pipeline runs end to end on real hardware — an NVIDIA GB10
> serving an NVFP4 language/vision model through vLLM and MiniMax-H3 NVFP4 through ComfyUI —
> producing a reel with synchronised speech from script text. It has filmed a real 22-shot
> screenplay; what that taught us is in [Running on the GX10](#running-on-the-gx10). The reference
> deployment is in `deploy/`.

## Requirements

- Python 3.12+
- ffmpeg and ffprobe on `PATH` for real runs (the tests use stand-ins)

A GPU is **not** required to develop or test: the suite runs against mocked model adapters. Real
runs need the services described in [Running on the GX10](#running-on-the-gx10).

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

Plan first, read the plan, then film exactly that plan:

```bash
movie-director preflight                                   # check binaries, scripts and endpoints
movie-director plan --script screenplay.txt --json plan.json   # shot list only, no rendering
movie-director run --plan plan.json --run-id my-movie-v1   # film the plan you just read
movie-director inspect --run-id my-movie-v1                # what happened, take by take
```

**Why plan separately.** The Director has to fit every shot and every spoken line into a single
answer, and on a long script it sometimes leaves lines out. When that happens it is retried, but
on the first real screenplay all three attempts failed one night and the run died before
rendering anything, while the same script planned cleanly twice the next morning. `plan` takes a
minute or two and touches no GPU time, so if it fails, just run it again.

**What to check in the plan.** `plan` prints the shot list and saves it as JSON:

- the shot count and total length are sensible;
- the `style` line is a look you want (avoid "letterboxed": the video model paints the bars in);
- each shot lists the characters actually *visible* in it, and its description names every one
  of them ("a two-shot of Jonathan and Claude", never just "a two-shot"). The video model is told
  which reference picture is which name and how many people the frame holds, so an unnamed
  second person comes out as a copy of the first;
- a line spoken by someone the camera is not on — an insert of an object, a close-up of the
  listener — is marked `(V.O.)`. It is heard off-screen and sends no face to the video model;
- every line of dialogue is there, in script order, with the right speaker;
- title cards carry their words in `TEXT:`, which is the only text allowed in the frame.

If you don't like it, run `plan` again for a fresh breakdown, or edit `plan.json` by hand. `run`
validates the file and refuses one it cannot read.

**Film it.** `run --plan` never calls the Director, so the reel follows the plan you read.
`run --script` still plans and films in one go, which is fine for short scripts. Pass the same
`--plan` with `--resume` to continue a run that stopped (see below).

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

### Assets

Reference material lives in a directory per character, plus an optional `scene/` directory of
location references sent with every shot.

```
assets/characters/marlowe/marlowe-face.jpg
assets/characters/marlowe/marlowe-voice.wav
assets/characters/narrator/narrator-voice.wav     # voice-over only: no image needed
assets/scene/01-office.jpg
```

- A character seen on screen needs an image. A voice-over speaker needs only a voice clip.
- With `require_voice_clips = false` in `[pipeline]`, a speaker without a clip gets a voice
  invented by the video model. Set it to `true` to insist on a recording for everyone who speaks.
- **Use a tight face crop per character and one image of the location.** The video model copies
  its references literally. Full-length studio portraits and isolated prop photos put the cast
  on studio backdrops and turn shots into collages. Faces alone, with no location reference, did
  the same. Faces plus one location image kept every shot in the room.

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
`run.json` records each shot's outcome (accepted, accepted as the best of N rejected takes, or
failed) for `inspect`, but resume never reads it. Resume with the same `--plan`: re-planning can
give the same shot ids to different shots.

### Trying it without any models

Point the config at the stand-ins in `tests/fixtures/` and a run completes with no GPU, no network
and no ffmpeg — the same path the test suite exercises. See `tests/test_cli.py` for a worked
example.

## Running on the GX10

The reference deployment is one NVIDIA GB10 box (aarch64, 121 GB unified memory) running two
services side by side, with the pipeline driving both over HTTP:

| Service | Port | Serves | Start |
|---|---|---|---|
| vLLM | 8000 | `nvidia/Qwen3.6-35B-A3B-NVFP4` as Director, Asset Manager and Evaluator | `deploy/serve-vllm.sh` |
| ComfyUI | 8188 | MiniMax-H3 ref2va (pruned NVFP4) for video and speech | `main.py` in the ComfyUI checkout |

### Start the services

```bash
nohup ~/movie-director/deploy/serve-vllm.sh > ~/vllm.log 2>&1 < /dev/null &
cd ~/ComfyUI && setsid nohup ~/comfy-env/bin/python main.py --listen 127.0.0.1 --port 8188 \
  > ~/comfyui.log 2>&1 < /dev/null &

curl -s -o /dev/null -w "vllm %{http_code}\n"  http://127.0.0.1:8000/v1/models
curl -s -o /dev/null -w "comfy %{http_code}\n" http://127.0.0.1:8188/system_stats
```

vLLM takes a few minutes to load and compile. It shells out to `ninja`, so the venv's `bin/` must
be on `PATH`; `serve-vllm.sh` does that. Its context is 32,768 tokens, which is why the Evaluator
downscales keyframes to 768 px before sending them.

### Deploy the code

The box holds an rsync copy of the repo, not a git checkout. From the laptop:

```bash
rsync -az --delete --exclude .venv --exclude .git --exclude '__pycache__' --exclude '.*_cache' \
  ./ gx10:~/movie-director/
rsync -anc --delete --exclude .venv --exclude .git --exclude '__pycache__' --exclude '.*_cache' \
  ./ gx10:~/movie-director/     # dry run: no output means the box matches
```

### One folder per movie

Keep each movie's inputs together and copy the folder to the box:

```
~/md-inputs/<movie>/
  screenplay.txt
  movie-director.toml     # start from deploy/gx10.toml; point asset_root at assets/ below
  plan.json               # from `plan --json`
  assets/characters/...   # see Assets above
  assets/scene/...
```

### Film

```bash
cd ~/movie-director
export MOVIE_DIRECTOR_H3_STEPS=10 MOVIE_DIRECTOR_H3_TURBO=0     # see Render quality below
C=~/md-inputs/<movie>/movie-director.toml
.venv/bin/movie-director --config $C plan --script ~/md-inputs/<movie>/screenplay.txt \
  --json ~/md-inputs/<movie>/plan.json
# read the plan, then:
nohup .venv/bin/movie-director --config $C run --plan ~/md-inputs/<movie>/plan.json \
  --run-id <movie>-v1 > ~/md-output/<movie>-v1.log 2>&1 &

.venv/bin/movie-director --config $C inspect --run-id <movie>-v1    # any time, from any shell
```

`nohup` keeps the run alive when ssh drops. The `export` has to be in the same shell as the
`nohup`, or the run quietly falls back to the defaults. Run one render at a time, because two
jobs fight over the GPU and both slow down.

### Render quality

The ComfyUI client reads these environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `MOVIE_DIRECTOR_H3_STEPS` | `4` | sampling steps |
| `MOVIE_DIRECTOR_H3_TURBO` | `1` | `1` uses the 4-step turbo LoRA, `0` the full model |
| `MOVIE_DIRECTOR_H3_REF_SIZE` | `match` | `match` or `max`: resolution of reference images |
| `MOVIE_DIRECTOR_H3_WIDTH` / `_HEIGHT` | `864` / `480` | output size |
| `MOVIE_DIRECTOR_COMFYUI_URL` | `http://127.0.0.1:8188` | ComfyUI endpoint |

**Use `STEPS=10 TURBO=0` for anything you mean to keep.** On the same seed and prompt, 4-step
turbo melted faces, smeared hands and added ghost figures, and `REF_SIZE=max` did not help. Ten
full steps gave clean, stable people and followed the shot description. Ten steps take about
4 minutes per 8-second take (about 10 minutes for 15 seconds), against about 2 for turbo. A
22-shot film with up to 3 attempts per shot is an overnight job. Turbo remains the default
because it is fine for smoke tests. Put the quality settings in the `model_id` label in your
toml (e.g. `...-NVFP4-10step`), so `take.json` records what produced each take.

### Known limits

- A take is at most 15 seconds, so very long speeches are cut short. Split them in the
  screenplay.
- The video model can misspell long on-screen text: "JONATHIAN", "Unfished". Short title cards
  are usually fine. For long epigraphs, consider adding the text in post with ffmpeg.
- The first second of a take is sometimes dark or framed on the back of a head before it settles.
- The Evaluator does not yet penalise extra, unscripted people in the frame.

### Traps

- `pkill -f <pattern>` over ssh can match the ssh command itself and kill your session. Use
  `pgrep`/`kill` with a bracketed pattern such as `'[m]ain.py'`.
- Shell variables like `$C` do not survive into a new ssh session. Set them again, or use full
  paths.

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
