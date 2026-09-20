# Requirements: Phase 3 — Pipeline State Machine

## Scope

The runner, its states, and its retry policy — driven entirely by stub stages. No model call, no
subprocess, no HTTP. Principle 3 says the state machine must be proven before GPU time is spent;
this phase is where that becomes possible, and every later phase plugs into what is built here.

### In scope

| Module | Contents |
|---|---|
| `pipeline/state.py` | `StageState` enum, the legal transition table, `TransitionRecord` |
| `pipeline/context.py` | `ShotContext` — frozen, carries everything a shot has accumulated |
| `pipeline/stage.py` | The `Stage` protocol |
| `pipeline/retry.py` | `RetryPolicy` — bounded attempts and deterministic reseeding |
| `pipeline/errors.py` | `PipelineError` and its stage-scoped subclasses |
| `pipeline/runner.py` | `Pipeline` — sequential stages per shot, bounded concurrency across shots |

### Explicitly NOT in scope

- No real stages. `DirectorStage`, `AssetManagerStage` and friends arrive in Phases 6–9.
- No adapters, no config loading.
- No persistence of run state. A run lives in memory; ADR-001 explicitly declined durable
  execution.

## Decisions

All three were put to the user; all three took the recommended option.

- **Immutable `ShotContext`.** Each stage receives a frozen context and returns a new one with its
  artefact attached, via `model_copy(update=...)`. Consistent with the Phase 2 schemas, and it means
  a retry can be reasoned about: the context that produced a rejected take still exists unmodified.

- **Bounded shot concurrency plus an exclusive generator lock.** An `asyncio.Semaphore` caps shots
  in flight; a separate `asyncio.Lock` guards stages that declare `exclusive = True`. The vLLM
  stages overlap usefully while renders stay strictly one at a time. There is one GPU, and two
  shots reaching the generator together would try to load the video model twice — an OOM that would
  otherwise only surface at Phase 11.

- **Retry re-runs generation and evaluation only, and the run continues past a terminal failure.**
  A rejected take means the seed was unlucky, not that the shot description was wrong; re-deriving
  the shot list would burn LM tokens for nothing. A shot that exhausts its attempts is marked
  `FAILED`, the remaining shots still render, and the run report names what failed.

### Deviation from the roadmap sketch

The roadmap wrote the protocol as `async def run(ctx: ShotContext) -> StageResult`. The immutable
context decision supersedes that: `run` returns a **new `ShotContext`**, and there is no separate
`StageResult` type. A `StageResult` would have duplicated the context's fields or wrapped it for no
gain.

### Consequent design choices

- **The retry decision is data, not an exception.** `ShotContext.needs_retry` is a property derived
  from its `EvaluationReport`. A stage signals rejection by attaching a failing report, not by
  raising. Exceptions stay reserved for genuine faults, which keeps the two paths distinguishable
  in the transition log.
- **Stages declare their own metadata** — `name`, the `StageState` they occupy, `exclusive`, and
  `retry_entry`. The runner reads these rather than matching on stage names, so adding a stage does
  not mean editing the runner.
- **Seeds are derived deterministically** from a base seed and the attempt number, so a rerun of
  attempt 3 reproduces attempt 3 (Principle 4).

## Context

### Mission principles in play

- **Principle 3** — this is the phase that makes "prove it before the GPU" true. Every transition,
  retry path, and failure mode must be assertable with zero hardware.
- **Principle 4** — `ShotContext.history` is the transition log; each `Take` already carries its own
  seed, so an accepted shot can be traced back through every attempt that preceded it.
- **Principle 5** — nothing in `pipeline/` may name a model, a vendor, or an adapter.

### Where the Director and Post-Production sit

This state machine is **per shot**, and begins once shots exist. The Director is a *run-level*
stage that produces the shot list, and Post-Production is a *run-level* stage that consumes accepted
renders. Neither belongs in `StageState`; both are wired above the runner in Phase 6 and Phase 10.
Stating this now prevents `StageState` accreting states that only ever apply to one shot in a run.
