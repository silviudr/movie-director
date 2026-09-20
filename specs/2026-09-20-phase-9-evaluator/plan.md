# Plan: Phase 9 — Evaluator Stage

---

## Group 1: ffmpeg Adapter

1. `adapters/errors.py` (additive): `FfmpegError(AdapterError)` carrying the command, return code
   and stderr tail.

2. `adapters/ffmpeg.py`:
   - `async def probe_duration(clip, *, ffprobe: Path, timeout_seconds) -> float`
   - `async def extract_keyframes(clip, *, ffmpeg, ffprobe, count, into, timeout_seconds)
     -> tuple[Path, ...]` — probes duration, samples at evenly spaced fractions from 5% to 95%,
     runs one `ffmpeg -nostdin -y -ss <t> -i <clip> -frames:v 1 <out>` per frame
   - `KeyframeExtractor` Protocol plus `FfmpegKeyframeExtractor` implementing it
   - fixed argv, no shell, stdout and stderr captured, timeouts kill the process

---

## Group 2: Shared Re-ask

3. `stages/reask.py` — `ask_with_reask(client, messages, schema, *, max_reask_attempts,
   build_reask, on_exhausted)`: issues the call, and on `SchemaValidationError` appends the
   assistant's raw content plus a corrective turn, bounded.

4. Rewrite `Director.direct` to call it. Behaviour must be identical; the Phase 6 tests are the
   proof.

---

## Group 3: Prompts

5. `stages/prompts.py` (additive):
   - `EVALUATOR_SYSTEM_PROMPT` — the five criteria, and the scoring direction stated explicitly:
     0.0–1.0, higher always better, `burned_in_text = 1.0` means **no** text present
   - `evaluator_user_prompt(shot, *, reference_count, keyframe_count)`
   - `evaluator_reask_prompt(feedback)`

---

## Group 4: Evaluator Stage

6. `stages/evaluator.py`:
   - `EvaluationResponse` wire model — `scores` (one entry per criterion), `notes`; a validator
     requiring **all five** criteria exactly once
   - `EvaluatorStage` — `name = "evaluator"`, `state = StageState.EVALUATING`,
     `exclusive = False`, `retry_entry = False`
   - `__init__(client, extractor, layout, *, keyframe_count, threshold, max_reask_attempts)`
   - `run(ctx)`: extract keyframes into the take directory, build one message carrying reference
     images then keyframes, ask, convert to `EvaluationReport`, write the sidecar, attach

7. `storage.py` (additive): `EVALUATION_NAME`, `evaluation_path`, `write_evaluation`.

---

## Group 5: Fakes and Tests

8. `tests/fixtures/fake_ffmpeg.py` and `fake_ffprobe.py` — executable scripts. The ffmpeg fake
   parses `-ss`, `-i` and the output path and writes a small PNG-like file; the ffprobe fake prints
   a duration. Both support a failure directive.

9. `tests/test_ffmpeg_adapter.py`:
   - duration probed from ffprobe output
   - the requested number of keyframes is produced, named predictably
   - timestamps are evenly spaced within the clip and never at 0 or the exact end
   - a non-zero ffmpeg exit raises `FfmpegError` with stderr
   - argv is fixed, with no shell
   - a malformed duration raises rather than silently defaulting

10. `tests/test_evaluator_stage.py`, driving a real `VllmClient` over `MockTransport`:
    - a passing report attaches an `EvaluationReport` with `passed` true and no retry needed
    - a failing criterion sets `needs_retry`
    - **burned-in text detected sets `needs_retry`** — the invariant checked after rendering
    - keyframes are extracted into the take directory
    - reference images and keyframes both reach the request as image content parts
    - the system prompt states the scoring direction
    - a report missing a criterion is re-asked, then accepted
    - re-ask exhaustion raises
    - the `evaluation.json` sidecar is written and parses back
    - the configured threshold is applied

11. `tests/test_pipeline_end_to_end.py` — assets, generator and evaluator together under the Phase 3
    runner:
    - a clean take is accepted on attempt 1
    - **fail-then-pass**: rejected once, reseeded, accepted on attempt 2, both take directories and
      both evaluation sidecars on disk
    - **fail-until-exhausted**: `FAILED` after exactly `max_attempts`, with a sidecar per attempt
