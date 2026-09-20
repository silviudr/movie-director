# Plan: Phase 3 — Pipeline State Machine

---

## Group 1: States and Transitions

1. `pipeline/state.py`:
   - `StageState(StrEnum)`: `PENDING`, `BINDING_ASSETS`, `GENERATING`, `EVALUATING`, `ACCEPTED`,
     `FAILED`
   - `TRANSITIONS: Mapping[StageState, frozenset[StageState]]` — the legal table:
     - `PENDING` → `BINDING_ASSETS`, `FAILED`
     - `BINDING_ASSETS` → `GENERATING`, `FAILED`
     - `GENERATING` → `EVALUATING`, `FAILED`
     - `EVALUATING` → `ACCEPTED`, `GENERATING` (the retry edge), `FAILED`
     - `ACCEPTED`, `FAILED` → nothing (terminal)
   - `TERMINAL_STATES: frozenset[StageState]`
   - `is_legal_transition(source, target) -> bool`
   - `TransitionRecord` — frozen model: `source`, `target`, `stage`, `attempt`, `at`, `detail`

---

## Group 2: Context

2. `pipeline/context.py` — `ShotContext`, frozen, `extra="forbid"`:
   - `shot: Shot`, `attempt: int`, `seed: int`, `state: StageState`
   - `asset_digests: dict[str, str]`, `take: Take | None`, `render: RenderResult | None`,
     `evaluation: EvaluationReport | None`
   - `history: tuple[TransitionRecord, ...]`
   - `needs_retry` property — true when an evaluation is attached and did not pass
   - `transition_to(state, *, stage, detail="") -> ShotContext` — validates against `TRANSITIONS`,
     raises `IllegalTransitionError`, appends a `TransitionRecord`
   - `begin_attempt(attempt, seed) -> ShotContext` — clears `take`, `render`, `evaluation`;
     keeps `history` and `asset_digests`
   - `with_artifacts(**) -> ShotContext` — typed helper wrapping `model_copy(update=...)`

---

## Group 3: Stage Protocol

3. `pipeline/stage.py` — `Stage(Protocol)`:
   - `name: str`, `state: StageState`, `exclusive: bool`, `retry_entry: bool`
   - `async def run(self, ctx: ShotContext) -> ShotContext`
   - Runtime-checkable, documented so implementers know the runner reads the metadata rather than
     matching on names

---

## Group 4: Retry Policy

4. `pipeline/retry.py` — `RetryPolicy`, frozen:
   - `max_attempts: int = 3` (>= 1)
   - `should_retry(attempt) -> bool`
   - `seed_for(base_seed, attempt) -> int` — deterministic and stable across runs; attempt 1
     returns `base_seed` unchanged so a first take is reproducible from the base alone

---

## Group 5: Errors

5. `pipeline/errors.py`:
   - `PipelineError` base
   - `IllegalTransitionError(source, target)`
   - `StageExecutionError(stage, shot_id, attempt, cause)` — chains the original via `raise ... from`
   - `RetryExhaustedError(shot_id, attempts)`
   - Every message names the stage, the shot, and the attempt

---

## Group 6: Runner

6. `pipeline/runner.py`:
   - `Pipeline(stages, *, retry_policy, max_concurrent_shots=2)`
   - Validates at construction: at least one stage, exactly one `retry_entry`, stage states form a
     legal path through `TRANSITIONS`
   - `async def run_shot(shot, *, base_seed) -> ShotContext`:
     - walks stages in order, transitioning before each
     - holds the exclusive lock around any stage with `exclusive = True`
     - on `needs_retry`: if the policy allows, `begin_attempt` with a derived seed and jump to the
       retry-entry stage; otherwise transition to `FAILED` with a retry-exhausted detail
     - wraps any stage exception in `StageExecutionError`, transitions to `FAILED`, returns the
       context rather than propagating
   - `async def run(shots, *, base_seed) -> RunReport` — `asyncio.TaskGroup` over shots, bounded by
     a semaphore
   - `RunReport` — `accepted`, `failed`, `total`, `all_accepted`

7. `pipeline/__init__.py` re-exports the public names with `__all__`.

---

## Group 7: Tests

8. `tests/stubs.py` — configurable stub stages: one that succeeds, one that raises, one that
   attaches a failing evaluation for the first N attempts then passes, one that records the seed it
   saw. Fully typed.

9. `tests/test_state.py` — every legal transition accepted, a representative illegal set rejected,
   terminal states have no outgoing edges, the retry edge exists.

10. `tests/test_context.py` — `transition_to` appends history and rejects illegal moves;
    `begin_attempt` clears artefacts but preserves history and asset digests; `needs_retry`
    true/false/none cases; the context is frozen.

11. `tests/test_retry.py` — bounds honoured; attempt 1 returns the base seed; derived seeds are
    deterministic, differ per attempt, and stay in range.

12. `tests/test_runner.py`:
    - happy path reaches `ACCEPTED` with the expected transition sequence
    - a raising stage yields `FAILED`, a `StageExecutionError` cause naming stage/shot/attempt, and
      does not propagate
    - **fail-then-pass**: rejected once, retried with a *different* seed, ends `ACCEPTED` on
      attempt 2, and the history shows the `EVALUATING → GENERATING` edge
    - **retry exhaustion** ends `FAILED` after exactly `max_attempts` attempts
    - retry re-enters at the retry-entry stage, not at the start — assert the asset-binding stub ran
      exactly once across two attempts
    - **exclusivity**: with `max_concurrent_shots=4`, an instrumented exclusive stage never observes
      overlap, while a non-exclusive stage does
    - concurrency is bounded: peak observed in-flight shots never exceeds the limit
    - one shot failing does not stop the others; `RunReport` counts both
    - construction rejects: no stages, zero or several `retry_entry` stages, an illegal state path
