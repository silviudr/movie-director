# Validation: Phase 8 — Generator Adapter & Stage

## Automated

- [ ] `pytest`, `ruff check .`, `ruff format --check .`, `mypy` all exit 0

### Specific assertions required

- [ ] A successful render writes the clip and returns its path
- [ ] The job file round-trips into an equal `GeneratorJob`
- [ ] **Dialogue text never appears in `GeneratorJob.visual_prompt`** — the separation survives to
      the process boundary
- [ ] `negative_prompt` names subtitles, captions and on-screen text
- [ ] The seed from the context reaches the script unchanged
- [ ] Voice clips and reference images reach the script as paths
- [ ] Non-zero exit raises `GeneratorExitError` carrying the stderr tail
- [ ] A clean exit producing no file raises `GeneratorOutputError`
- [ ] Exceeding the timeout raises `GeneratorTimeoutError`, and the process is killed rather than
      orphaned
- [ ] **argv is exactly `[interpreter, script, job_path]`** — no shell, no interpolation
- [ ] Layout paths nest correctly, and a shot id containing `../` cannot escape the run directory
- [ ] The sidecar parses back to an equal `Take`
- [ ] A retry writes to a different take directory with a different seed; both survive
- [ ] Through the Phase 3 runner, a rejected take retries and both takes exist on disk
- [ ] `GeneratorStage.exclusive` and `.retry_entry` are both true

## Manual

- [ ] No `shell=True`, no `os.system`, no string interpolation into a command anywhere
- [ ] The adapter composes the payload; nothing in `schemas/` or `pipeline/` does
- [ ] `backlog/2026-09-20-generator-pluggability.md` remains **open and unchanged** — the narrow
      `VideoRenderer` Protocol is a test seam, not the pipeline-shape decision that note asks about
- [ ] `backlog/2026-09-20-asset-store-and-provenance.md` is updated to record the layout as decided
      while keeping the **indexing** question open with its Phase 9 trigger
- [ ] The repository ships no inference script; `generator.script_path` still points at the user's
- [ ] Suite needs no GPU and no network

## Principle Check

- [ ] **Caption safety** — visual, dialogue and sound stay separate to the last boundary; negative
      cues suppress on-screen text and live outside the visual prompt
- [ ] **Reproducibility** — job file, seed, model id and asset digests all recorded; the sidecar
      sits beside the clip it produced
- [ ] **No GPU required** — subprocess paths exercised against a real fake script
- [ ] **Narrow interfaces** — `GeneratorStage` knows nothing about evaluation or stitching
- [ ] **Nothing machine-specific** — interpreter, script path and roots all from settings

## Constitution Consistency

- [ ] Runtime dependencies unchanged
- [ ] No workflow-orchestration dependency (ADR-001)
- [ ] `specs/tech-stack.md` gaps section updated if the asset-store entry changed status

## Definition of Done

All automated checks green, all manual checks confirmed, roadmap Phase 8 ticked and marked
`(Complete)`, backlog note updated, `CHANGELOG.md` updated, merged into `main` and pushed.
