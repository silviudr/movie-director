# Plan: Phase 8 — Generator Adapter & Stage

---

## Group 1: Output Layout

1. `storage.py` — `RunLayout`, frozen:
   - `output_root: Path`, `run_id: str`
   - `run_dir`, `shot_dir(shot_id)`, `take_dir(shot_id, seed)`
   - `clip_path(shot_id, seed)` → `.../clip.mp4`, `job_path(...)` → `.../job.json`,
     `sidecar_path(...)` → `.../take.json`
   - `ensure_take_dir(shot_id, seed) -> Path`
   - `write_sidecar(take) -> Path` — dumps the `Take` as JSON beside its clip
   - `new_run_id()` helper — UTC timestamp plus a short random suffix, sortable

2. Path segments are slugified so a shot id can never escape the run directory.

---

## Group 2: Job Contract

3. `adapters/generator.py` wire models, frozen and `extra="forbid"`:
   - `JobDialogueLine` — `character`, `text`, `voice_clip: Path | None`
   - `JobSoundCue` — `description`
   - `GeneratorJob` — `shot_id`, `attempt`, `seed`, `model_id`, `duration_seconds`,
     `visual_prompt`, `dialogue`, `sound`, `negative_prompt`, `reference_images`, `output_path`
   - `DEFAULT_NEGATIVE_PROMPT`
   - `build_job(...)` — assembles a job from a `ShotContext`, binding each speaker's voice clip and
     collecting reference images from the resolved assets

---

## Group 3: Errors

4. `adapters/errors.py` (additive):
   - `GeneratorError(AdapterError)`
   - `GeneratorExitError` — non-zero exit; carries returncode and captured stderr tail
   - `GeneratorTimeoutError` — exceeded `timeout_seconds`; process killed
   - `GeneratorOutputError` — exited cleanly but produced no output file

---

## Group 4: Renderer

5. `VideoRenderer(Protocol)` — `async def render(job: GeneratorJob) -> Path`.

6. `SubprocessRenderer`:
   - `__init__(settings: GeneratorSettings, layout: RunLayout)`
   - writes the job to `job.json` in the take directory
   - `asyncio.create_subprocess_exec(python_executable, script_path, job_path)` — no shell, fixed
     argv, stdout and stderr captured
   - `asyncio.wait_for` on the timeout; on expiry kill the process, await it, raise
     `GeneratorTimeoutError`
   - non-zero exit raises `GeneratorExitError` with the stderr tail
   - a clean exit with no output file raises `GeneratorOutputError`

---

## Group 5: Stage

7. `stages/generator.py` — `GeneratorStage`:
   - `name = "generator"`, `state = StageState.GENERATING`, `exclusive = True`,
     `retry_entry = True`
   - builds the job, renders, constructs `Take` and `RenderResult`, writes the sidecar
   - `Take.resolved_visual_prompt` is the shot's prompt, caption-checked by Phase 2's validator;
     `Take.negative_prompt` carries the suppression cues

---

## Group 6: Fake Script and Tests

8. `tests/fixtures/fake_inference.py` — a real script: reads the job file, and depending on
   directives inside it either writes a fake clip, exits non-zero, sleeps past the timeout, or
   exits cleanly writing nothing.

9. `tests/test_storage.py` — path construction, nesting, sidecar round-trip, `new_run_id`
   sortability, and that a hostile shot id cannot escape the run directory.

10. `tests/test_generator_adapter.py`, spawning the real interpreter:
    - a successful render writes the clip and returns its path
    - the job file lands on disk and round-trips back into `GeneratorJob`
    - **dialogue text never appears in the job's `visual_prompt` field**
    - the negative prompt names subtitles, captions and on-screen text
    - the seed reaches the script unchanged
    - voice clips and reference images reach the script as paths
    - non-zero exit raises `GeneratorExitError` carrying stderr
    - a clean exit with no file raises `GeneratorOutputError`
    - exceeding the timeout raises `GeneratorTimeoutError` and the process does not survive
    - argv contains exactly the interpreter, the script and the job path — no shell string

11. `tests/test_generator_stage.py`:
    - produces a `Take` and `RenderResult` with the context's seed and the configured model id
    - the sidecar is written and parses back to an equal `Take`
    - asset digests from Phase 7 reach the `Take`
    - a retry renders to a different take directory and records a different seed
    - **through the Phase 3 runner**: a rejected take retries, and both takes exist on disk
    - the stage is `exclusive` and `retry_entry`
