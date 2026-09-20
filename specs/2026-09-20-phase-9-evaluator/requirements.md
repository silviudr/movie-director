# Requirements: Phase 9 — Evaluator Stage

## Scope

The stage that decides whether a rendered take is good enough to keep. This is where the retry
loop finally closes with real data, and where Principle 2 gets checked *after* rendering rather
than only before.

### In scope

| Module | Contents |
|---|---|
| `adapters/ffmpeg.py` | `probe_duration`, `extract_keyframes`, `FfmpegError` |
| `stages/reask.py` | the bounded re-ask helper, extracted from the Director |
| `stages/evaluator.py` | wire schema, `EvaluatorStage` |
| `stages/prompts.py` | evaluator prompts (additive) |
| `storage.py` | `evaluation.json` sidecar (additive) |

### Explicitly NOT in scope

- No stitching or loudness normalisation — Phase 10.
- No index over runs. See the decision below.

## Decisions

Three questions were put to the user; all three took the recommended option.

- **Three evenly spaced keyframes, count configurable.** A face that holds at the start and falls
  apart by the end is the characteristic failure, so sampling across the shot matters more than
  sampling densely. Timestamps are taken at 5%, 50% and 95% of the clip rather than at 0 and the
  exact end, because seeking to the final frame is unreliable.

- **One vision call per take**, carrying the reference images and the keyframes together and
  returning a structured report covering all five criteria. The model can compare identity
  directly, and it is one round trip rather than five for every take including those that pass.

- **No index yet — the backlog trigger fired and the answer is "not now".** Each take's report is
  written beside it as `evaluation.json`, so the data exists. The note's own criterion was "after a
  dozen runs, is walking the tree painful?", and there have been zero runs. Building a query layer
  before anyone has wanted to query anything is speculative. The note is updated to record that the
  trigger fired, what was decided, and a new trigger: after the first real renders in Phase 11.

### Consequent design choices

- **Duration is probed with ffprobe**, not taken from `RenderResult.duration_seconds`. That field
  records the *intended* length from the shot; the file on disk is what we actually have to seek
  into, and a generator that returns something slightly shorter would otherwise make the last
  keyframe extraction fail. Phase 4 put `paths.ffprobe` in config for exactly this.

- **Score direction is uniform and must be stated explicitly.** All criteria run 0.0–1.0 with
  higher always better, *including* the negative ones: `BURNED_IN_TEXT = 1.0` means no text was
  found. This is the single most invertible thing in the phase, so the system prompt says it in as
  many words and a test asserts the prompt says it.

- **The re-ask loop is extracted and shared.** The Director grew a bounded re-ask in Phase 6; the
  Evaluator needs the same behaviour, and a vision model omitting one criterion should be corrected
  rather than failing the shot. `stages/reask.py` now holds it and both stages call it. The Phase 6
  tests pin the Director's behaviour and must pass unchanged.

- **The wire schema requires all five criteria.** A report missing one is a validation failure,
  which means it is re-asked with feedback rather than silently scoring a partial take.

- **Rejection stays data, not an exception.** The stage attaches a failing `EvaluationReport`;
  Phase 3's runner reads `needs_retry` and reseeds. Nothing here knows about retries.

- **ffmpeg is invoked with a fixed argv and no shell**, like the generator. Tests point
  `paths.ffmpeg` and `paths.ffprobe` at executable fake scripts, so the real subprocess code runs
  without depending on the developer's machine having ffmpeg installed.

## Context

### Mission principles in play

- **Principle 2** — burned-in text is a first-class criterion, so the invariant is enforced before
  rendering *and* verified after it. A take that slipped through and burned captions into the frame
  gets caught and reseeded.
- **Principle 4** — the report is persisted beside the take it judged, with the same seed in its
  path, so a decision can be traced back to the artefact that caused it.
- **Principle 3** — the whole path runs with no GPU and no ffmpeg on the machine.
