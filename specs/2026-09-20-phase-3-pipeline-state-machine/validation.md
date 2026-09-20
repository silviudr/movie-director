# Validation: Phase 3 — Pipeline State Machine

## Automated

- [ ] `pytest` exits 0
- [ ] `ruff check .` and `ruff format --check .` exit 0
- [ ] `mypy` exits 0 (strict, package and tests)

### Specific assertions required

- [ ] Every transition in `TRANSITIONS` is exercised by a test; terminal states have no successors
- [ ] `ShotContext` is frozen; `transition_to` returns a new object and appends exactly one record
- [ ] An illegal transition raises `IllegalTransitionError` naming both states
- [ ] `begin_attempt` clears `take`, `render`, `evaluation`; preserves `history` and `asset_digests`
- [ ] `RetryPolicy.seed_for(base, 1) == base`; attempts 2..N are deterministic and distinct
- [ ] Happy path ends `ACCEPTED` with transition sequence
      `PENDING → BINDING_ASSETS → GENERATING → EVALUATING → ACCEPTED`
- [ ] A stage raising ends the shot `FAILED` with a `StageExecutionError` naming stage, shot, and
      attempt — and the exception does **not** escape `run_shot`
- [ ] Fail-then-pass: ends `ACCEPTED` on attempt 2, seeds differ between attempts, and history
      contains the `EVALUATING → GENERATING` edge
- [ ] Retry exhaustion: ends `FAILED` after exactly `max_attempts` attempts
- [ ] Retry re-enters at the retry-entry stage — a pre-retry stub runs **once** across two attempts
- [ ] Exclusive stages never overlap even at `max_concurrent_shots=4`; non-exclusive stages do
- [ ] Peak concurrent shots never exceeds `max_concurrent_shots`
- [ ] One shot failing does not prevent others completing; `RunReport` counts both correctly
- [ ] `Pipeline(...)` construction rejects: empty stages, zero or multiple `retry_entry` stages, and
      a stage ordering whose states are not a legal path

## Manual

- [ ] Nothing in `pipeline/` imports `httpx`, `subprocess`, or a schema-external model name
      (Principle 5) — grep for `h3`, `minimax`, `qwen`, `vllm`, `ffmpeg`
- [ ] No workflow-framework dependency crept in (ADR-001); `asyncio` only
- [ ] Reading `runner.py` start to finish, the retry path is obvious without cross-referencing
- [ ] Error messages name stage, shot, and attempt — enough to debug a run from a log alone
- [ ] The test suite still needs no GPU and no network

## Principle Check

- [ ] **No GPU required** — the whole state machine is proven with stubs
- [ ] **Reproducibility** — seeds derive deterministically; `history` records every transition
- [ ] **Nothing machine-specific** — no paths, hosts, or model names
- [ ] **Narrow interfaces** — `Stage` is a Protocol; the runner depends on nothing else
- [ ] **Caption safety** — *N/A.* Unchanged from Phase 2; no prompt handling here

## Constitution Consistency

- [ ] Runtime dependencies unchanged: `pydantic`, `pydantic-settings`, `httpx`
- [ ] Neither backlog question resolved; `asset_digests` still implies no on-disk layout
- [ ] `StageState` contains only per-shot states — Director and Post-Production stay run-level

## Definition of Done

All automated checks green, all manual checks confirmed, roadmap Phase 3 ticked and marked
`(Complete)`, `CHANGELOG.md` updated via the changelog skill, branch merges cleanly into `main` and
is pushed to `origin`.
