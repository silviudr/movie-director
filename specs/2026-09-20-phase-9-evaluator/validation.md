# Validation: Phase 9 — Evaluator Stage

## Automated

- [ ] `pytest`, `ruff check .`, `ruff format --check .`, `mypy` all exit 0
- [ ] **Every Phase 6 Director test passes unchanged** after the re-ask extraction

### Specific assertions required

- [ ] Duration is probed via ffprobe; a malformed value raises rather than defaulting
- [ ] The configured number of keyframes is produced, into the take directory
- [ ] Keyframe timestamps are evenly spaced and never at 0 or the exact clip end
- [ ] A non-zero ffmpeg exit raises `FfmpegError` carrying stderr
- [ ] ffmpeg argv is fixed with no shell
- [ ] Reference images **and** keyframes both reach the vision request as image content parts
- [ ] The system prompt states that scores run 0.0–1.0, higher better, and that
      `burned_in_text = 1.0` means no text present
- [ ] A passing report leaves `needs_retry` false
- [ ] A failing criterion sets `needs_retry` true
- [ ] **Burned-in text detected sets `needs_retry`** — Principle 2 verified after rendering
- [ ] A report missing a criterion is re-asked, then accepted
- [ ] Re-ask exhaustion raises rather than scoring a partial take
- [ ] `evaluation.json` is written beside the take and parses back to an equal report
- [ ] The configured threshold is applied
- [ ] End to end: clean take accepted on attempt 1
- [ ] End to end: fail-then-pass reaches `ACCEPTED` on attempt 2, with two take directories and two
      evaluation sidecars on disk
- [ ] End to end: fail-until-exhausted ends `FAILED` after exactly `max_attempts`

## Manual

- [ ] No `shell=True`, no string interpolation into any command
- [ ] The tests do not depend on ffmpeg being installed on the machine
- [ ] The evaluator knows nothing about retries — it attaches a report and stops
- [ ] `backlog/2026-09-20-asset-store-and-provenance.md` records that the Phase 9 trigger fired,
      what was decided, and the new trigger
- [ ] Suite opens no sockets

## Principle Check

- [ ] **Caption safety** — burned-in text is a first-class criterion; the invariant is enforced
      before rendering and verified after it
- [ ] **Reproducibility** — the report is persisted beside the take it judged, under the same seed
- [ ] **No GPU required** — vision calls through `MockTransport`, ffmpeg through fake executables
- [ ] **Narrow interfaces** — `KeyframeExtractor` Protocol; the stage depends on `ChatClient`
- [ ] **Nothing machine-specific** — binary paths from settings

## Constitution Consistency

- [ ] Runtime dependencies unchanged
- [ ] No workflow-orchestration dependency (ADR-001)
- [ ] The three retry layers remain distinct

## Definition of Done

All automated checks green, all manual checks confirmed, roadmap Phase 9 ticked and marked
`(Complete)`, backlog note updated with the fired trigger, `CHANGELOG.md` updated, merged and pushed.
