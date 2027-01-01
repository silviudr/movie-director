# movie-director

A local-first, autonomous video generation pipeline: raw script text in, a finished,
audio-synchronised reel out — produced entirely on your own hardware.

The pipeline is the product. A Director model slices a script into fixed-length shots, an Asset
Manager binds character references and voice clips to each one, a video model renders them, an
Evaluator checks continuity and reseeds failures, and ffmpeg normalises and stitches the result.

> **Status: all twelve phases done.** The pipeline runs end to end on one NVIDIA GB10 desktop: an
> NVFP4 language/vision model on vLLM directs and judges, MiniMax-H3 NVFP4 through ComfyUI renders
> video with synchronised speech, and ffmpeg assembles the reel. It has made a 3.5-minute intro and a
> 20-minute, 146-shot episode; what that taught us is in [Running on the GX10](#running-on-the-gx10).

**Films made with it:** *Three Deaths, One Jonathan, and One Pie* -
[Intro](https://youtu.be/ZTi7wHcsAh8) and [Episode 1: The Discovery](https://youtu.be/jnjzEADkv-w).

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
- the `style` line is a look you want (avoid "letterboxed": the video model paints the bars in).
  To fix the look instead of leaving it to the Director, set `style` under `[pipeline]` in the
  config: every shot then gets exactly that;
- each shot lists the characters actually *visible* in it, and its description names every one
  of them ("a two-shot of Jonathan and Claude", never just "a two-shot"). The video model is told
  which reference picture is which name and how many people the frame holds, so an unnamed
  second person comes out as a copy of the first;
- a line spoken by someone the camera is not on — an insert of an object, a close-up of the
  listener — is marked `(V.O.)`. It is heard off-screen and sends no face to the video model;
- every line of dialogue is there, in script order, with the right speaker;
- title cards carry their words in `TEXT:`, which is the only text allowed in the frame;
- no **warnings** at the end. `plan` flags any character on screen who has no reference image
  (the shot would fail); an off-screen line by a character who has a face, laid over someone else
  (the video model tends to give that person the voice, so show the speaker instead); and glitch
  or distortion words in a shot with spoken lines (they garble the speech).

The Director is told every character who has a face in the asset library, not only the ones who
speak in this script, so a character who appears silently is still recognised and sent to the video
model - as long as the description names them.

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
~/movie-director/deploy/restart-services.sh    # stops both if running, starts both, waits for them
~/movie-director/deploy/stop-services.sh       # frees the GPU, e.g. for upscaling
```

`restart-services.sh` prints "both services up" once vLLM and ComfyUI answer, and puts their logs
in `~/vllm.log` and `~/comfyui.log`.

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

### Scripts in `deploy/`

Everything long runs detached with `setsid nohup ... < /dev/null &`, so it survives closing the
terminal; each script logs with timestamps. Paths default to the layout above and can be changed
through environment variables listed at the top of each script.

| Script | What it does |
|---|---|
| `serve-vllm.sh` | Serves the language/vision model for all three roles |
| `restart-services.sh` / `stop-services.sh` | Starts or stops vLLM and ComfyUI |
| `plan-parts.sh <film-dir>` | Plans every part of a multi-part film, up to four tries each |
| `film-parts.sh <film-dir> <name>` | Films every part in order from the reviewed plans, then joins them |
| `render-jobs.sh <jobs-dir>` | Renders a folder of H3 job files, e.g. casting close-ups |
| `casting-assets.sh face\|voice\|scene ...` | Turns a casting clip into a face, voice or location reference |
| `archive-shots.sh <run-id> <shot>...` | Moves shots aside so `--resume` renders them again |
| `upscale.sh <in> <out>` | Upscales a finished film to 1080p with SeedVR2, for release |
| `patch-missing.sh <film-dir> <name> <film-1080p> <out> [credits]` | Re-renders a finished film's missing shots - and, with `RESHOOT="3:7 9:3"`, reshoots accepted shots you found wrong when watching - and splices them into the 1080p version, without re-upscaling it all |
| `add-credits.sh <film> <credits.txt> <out>` | Appends an end-credits card drawn by ffmpeg, without re-encoding the film |

### Known limits

- A take is at most 15 seconds, so very long speeches are cut short. Split them in the
  screenplay.
- The video model can misspell long on-screen text: "JONATHIAN", "Unfished". Short title cards
  are usually fine. For long epigraphs, consider adding the text in post with ffmpeg.
- The first second of a take is sometimes dark or framed on the back of a head before it settles.
- The Evaluator sees still keyframes, never sound. It cannot tell who is speaking a line, so a
  mouth moving to someone else's voice-over has to be caught by watching. The prompt tells H3 that
  the people shown listen in silence during a voice-over, which fixed most of it in Episode 1.
- A person shown "inside" a screen works only as a video call: Jonathan in colour on a laptop
  rendered; Jonathan "in black and white on the screen" came out standing in the room.

### Traps

- `pkill -f <pattern>` over ssh can match the ssh command itself and kill your session. Use
  `pgrep`/`kill` with a bracketed pattern such as `'[m]ain.py'`.
- Shell variables like `$C` do not survive into a new ssh session. Set them again, or use full
  paths.

## Filming a multi-part film

A long script does not fit one Director answer: Episode 1 (146 shots, about 20 minutes) was filmed
as eight parts. Split the script wherever the look changes, because a run has one look:

```
~/md-inputs/<film>/
  part-1-<title>.txt ... part-8-<title>.txt    the screenplay, one file per part
  parts.txt                                    "1 apartment", "2 noir", ... - part and look
  movie-director-<look>.toml                   one config per look; each points at its own assets
  assets/characters/<name>/                    faces and voices, shared by every look
  assets-<look>/characters -> ../assets/characters
  assets-<look>/scene/                         that look's location image (none for a look that
                                               moves through many places)
```

**1. Cast.** If you have no reference images or voice recordings, H3 can make them: write one job
file per character (a head-and-shoulders close-up, speaking a line in character, no reference
images) and one per location (no people), render them, then cut the references:

```bash
setsid nohup deploy/render-jobs.sh ~/md-inputs/<film>/casting > cast.log 2>&1 < /dev/null &
deploy/casting-assets.sh face  <clips>/deea.mp4 ~/md-inputs/<film>/assets/characters/deea
deploy/casting-assets.sh voice <clips>/deea.mp4 ~/md-inputs/<film>/assets/characters/deea
deploy/casting-assets.sh scene <clips>/apartment.mp4 ~/md-inputs/<film>/assets-apartment/scene
```

A character seen in an existing reference image can get a consistent voice the same way: one job
with their face as reference, then `voice` only. Without a voice clip, H3 invents a new voice in
every shot.

**2. Plan and read the plans.**

```bash
setsid nohup deploy/plan-parts.sh ~/md-inputs/<film> > plan.log 2>&1 < /dev/null &
```

Read each `plan-part-N.txt` with the checklist under [Running it](#running-it). Give each look's
config its own `style` under `[pipeline]` (e.g. `style = "1940s film noir, high-contrast black and
white, hard shadows"`), so that parts sharing a world also share a look.

**3. Film.**

```bash
RETRY_SEED=5000 setsid nohup deploy/film-parts.sh ~/md-inputs/<film> <film> > film.log 2>&1 < /dev/null &
```

The result is `~/md-output/<film>.mp4`; each part is also in `~/md-output/runs/<film>-part-N/`.
Episode 1 took about 21 hours. `RETRY_SEED` gives every part that still has failed shots one more
pass with fresh seeds before the parts are joined; on both episodes so far it rescued most of them.

**4. Re-render what is not right.** Watch it, fix the plan of any shot that needs it, move those
shots aside and film again with fresh seeds. Everything else is kept:

```bash
deploy/archive-shots.sh <film>-part-3 7 8 9 12
SEED=1000 setsid nohup deploy/film-parts.sh ~/md-inputs/<film> <film> > film-v2.log 2>&1 < /dev/null &
```

## Upscaling for release

H3 renders at 864x480. For YouTube, upload at least 1080p: YouTube gives 1080p uploads several
times the bitrate of 480p ones, so the same picture looks noticeably cleaner, even from a plain
upscale. Two ways:

**Plain upscale - minutes, adds no detail.** On any machine with ffmpeg:

```bash
ffmpeg -i film.mp4 -vf "scale=1944:1080:flags=lanczos,crop=1920:1080,unsharp=5:5:0.4" \
  -c:v libx264 -preset slow -crf 16 -profile:v high -pix_fmt yuv420p -r 24 \
  -c:a aac -b:a 320k -ar 48000 -movflags +faststart film-1080p.mp4
```

**SeedVR2 - about 3.5 s per frame, adds real detail.** [SeedVR2](https://github.com/numz/ComfyUI-SeedVR2_VideoUpscaler)
is a video upscaler that works on whole clips, so it does not flicker. On the Episode 1 test it
restored the wire rim of Claude's glasses, eyelashes, hair strands and skin texture that a plain
upscale leaves as smudges, without changing who anyone is. Check on-screen text after upscaling:
it is the one place where invented detail could misspell something.

Install once, into ComfyUI's environment:

```bash
cd ~/ComfyUI/custom_nodes && git clone https://github.com/numz/ComfyUI-SeedVR2_VideoUpscaler
~/.local/bin/uv pip install --python ~/comfy-env/bin/python -r ComfyUI-SeedVR2_VideoUpscaler/requirements.txt
```

Then free the GPU and start the upscale (the 7B model, about 15 GB, downloads on first use):

```bash
deploy/stop-services.sh
setsid nohup deploy/upscale.sh ~/md-output/<film>.mp4 ~/upscale/<film>-1080p.mp4 \
  > ~/upscale/<film>.log 2>&1 < /dev/null &
```

`upscale.sh` puts the sound back (SeedVR2 writes picture only), crops H3's slightly-wider frame to
exactly 16:9 and encodes the way YouTube recommends. It queues itself behind any upscale already
running, so several films can be scheduled at once. Add end credits afterwards with `deploy/add-credits.sh`: the
card is drawn by ffmpeg, so the names are spelled exactly, and the film is not re-encoded. Expect about 5 hours for a 3.5-minute film
and about 32 hours for a 20-minute one; vLLM and ComfyUI stay stopped meanwhile
(`deploy/restart-services.sh` afterwards).

## Models, licences and credits

The code in this repository is MIT-licensed (see [`LICENSE`](LICENSE)). It contains **no model
weights**: you download each model yourself, and each comes with its own licence, which you accept
when you use it.

- **MiniMax H3** renders the video and speech. It is licensed under the **MiniMax H3 Community
  License Agreement**, which as of its August 2026 release does **not** cover the European Union,
  the United Kingdom, the Republic of Korea or the United States - including displaying its outputs
  there - and comes with an Acceptable Use Policy (for example: outputs published anywhere must be
  clearly disclosed as machine-generated; no impersonating real people without consent). Using
  this pipeline means using H3, so those terms apply to you directly: read the licence on the model
  card before you run it, and contact MiniMax for a licence if you are in, or publish into, an
  excluded territory. Powered by MiniMax H3.
- **Qwen3.6** (served by vLLM) directs the shots and judges the takes.
- **SeedVR2** (Apache-2.0, via [ComfyUI-SeedVR2_VideoUpscaler](https://github.com/numz/ComfyUI-SeedVR2_VideoUpscaler))
  upscales finished films; optional.
- **ComfyUI**, **vLLM** and **ffmpeg** do the serving and the editing.

Films made with it are AI-generated. Label them as such wherever you publish them.

## How this project is built

Spec-driven. Read these before changing anything:

| File | What it holds |
|---|---|
| [`specs/mission.md`](specs/mission.md) | Purpose, audience, and the five principles every phase is checked against |
| [`specs/tech-stack.md`](specs/tech-stack.md) | Pinned stack, stage-to-model map, ADR-001, and known gaps |
| [`specs/roadmap.md`](specs/roadmap.md) | The twelve phases, in order |
| [`specs/<date>-phase-N-*/`](specs/) | Per-phase requirements, plan, and validation criteria |
| [`backlog/`](backlog/) | Questions deliberately left open, each with a decision trigger |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to add a stage or swap an adapter, and the checks a change must pass |
| [`examples/`](examples/) | A small example project: a screenplay, a config and the asset layout |

## Licence

MIT — see [`LICENSE`](LICENSE).
