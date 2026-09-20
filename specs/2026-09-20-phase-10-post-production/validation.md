# Validation: Phase 10 — Post-Production & CLI

## Automated

- [ ] `pytest`, `ruff check .`, `ruff format --check .`, `mypy` all exit 0

### Specific assertions required

- [ ] Loudness measurement parses the JSON ffmpeg writes to stderr
- [ ] Each accepted clip is normalised with the **measured** values (two-pass), in shot order
- [ ] The reel is produced from the normalised clips, not the raw ones
- [ ] Stream-copy concatenation is used when it succeeds
- [ ] The re-encode fallback is used when stream-copy fails, and the reel still appears
- [ ] An empty clip list raises rather than producing a zero-length reel
- [ ] ffmpeg argv is fixed, with no shell
- [ ] **A full run from script text to reel**, all adapters faked, including one forced retry
- [ ] Failed shots are excluded from the reel and reported in the summary
- [ ] **Resume skips a shot with an accepted take on disk** and renders the others
- [ ] Resume against an empty run directory behaves exactly like a fresh run
- [ ] Clients created by the composition root are closed; injected ones are not
- [ ] CLI `run` returns 0 and produces a reel
- [ ] CLI `inspect` reports shots, seeds and verdicts
- [ ] CLI `preflight` reports issues with remedies and returns non-zero
- [ ] A missing script file yields a clear message and a non-zero code, not a traceback
- [ ] `--help` works for the top level and every subcommand

## Manual

- [ ] No `shell=True` or string interpolation into a command
- [ ] **Resume adds no state file** — the artefacts are the state, per the ADR-001 reconciliation
- [ ] Deleting the run directory is a complete reset
- [ ] The composition root is the only module that reads `Settings` and builds stages
- [ ] README documents the no-GPU run and is accurate against the shipped CLI
- [ ] Suite opens no sockets and needs no ffmpeg on the machine

## Principle Check

- [ ] **No GPU required** — a complete run, script text to reel, with nothing installed
- [ ] **Reproducibility** — the reel traces back through normalised clips to takes to seeds
- [ ] **Narrow interfaces** — post-production consumes clip paths and knows nothing upstream
- [ ] **Nothing machine-specific** — every path and endpoint from settings
- [ ] **Caption safety** — unchanged; no prompt handling in this phase

## Constitution Consistency

- [ ] Runtime dependencies unchanged: `pydantic`, `pydantic-settings`, `httpx`
- [ ] **ADR-001 holds** — resume is idempotent artefact reuse, not durable execution, and the
      requirements document states the distinction
- [ ] The backlog indexing question remains open with its Phase 11 trigger

## Definition of Done

All automated checks green, all manual checks confirmed, roadmap Phase 10 ticked and marked
`(Complete)`, `CHANGELOG.md` updated, merged into `main` and pushed.
