# Requirements: Phase 2 — Data Contracts

> **Note on intake.** The user delegated approval for this phase ("auto approve for phase 2"), so
> the Scope / Decisions / Context answers the `feature-spec` skill normally collects via
> `AskUserQuestion` were decided autonomously and are recorded below as explicit assumptions. Each
> is labelled **[assumed]**. They are the cheapest things in the project to overrule — nothing
> downstream depends on them yet.

## Scope

The Pydantic models the entire pipeline is built on, and the caption-safety invariant enforced in
code. This is the most consequential phase in the roadmap: every later phase either produces or
consumes these types, and Principle 5 says the contracts should outlive every model we plug in.

### In scope

| Model | Purpose |
|---|---|
| `DialogueLine` | One character's spoken line — never part of a visual prompt |
| `SoundCue` | One non-speech audio direction |
| `Shot` | A single renderable unit: visual prompt, dialogue, sound, duration, characters |
| `Scene` | An ordered collection of shots with its source text |
| `Take` | One render attempt's provenance: seed, model id, resolved prompt, asset digests |
| `RenderResult` | The artefact a take produced |
| `CriterionScore` / `EvaluationReport` | The evaluator's verdict on a take |

Plus `movie_director.schemas.caption_safety` — the named-rule engine that enforces the invariant,
and `movie_director.schemas.constants` — where the shot duration target lives, once.

### Explicitly NOT in scope

- **No prompt composition.** Nothing in `schemas/` may assemble a visual prompt, dialogue, and
  sound cues into a model-ready payload. `specs/mission.md` puts composition at the adapter
  boundary, and putting a `.to_prompt()` on `Shot` would quietly move the invariant's weakest point
  into the data layer.
- No configuration loading — Phase 4. The duration target is a module constant with a default;
  Phase 4 makes it settable.
- No `StageState`, no `ShotContext` — Phase 3.
- No HTTP, no subprocess, no filesystem I/O. These models are pure data.
- No asset-store path conventions (`backlog/2026-09-20-asset-store-and-provenance.md`).
  `Take.asset_digests` is a plain mapping; it does not imply a layout.

## Decisions

- **[assumed] Caption safety is its own module, not a validator lambda.**
  `schemas/caption_safety.py` exposes named rules and a `check_caption_safety(text)` function.
  Rationale: this invariant is the project's reason for existing, it gets reused by the Director's
  retry loop in Phase 6 and the Evaluator's burned-in-text criterion in Phase 9, and a rule engine
  with names produces error messages a model can actually act on when we feed a validation failure
  back to it.

- **[assumed] Two enforcement layers.**
  1. *Lexical* — `visual_prompt` is scanned for quoted speech, on-screen-text directives, and
     speaker attribution.
  2. *Cross-field* — a model validator rejects a `Shot` whose `visual_prompt` contains the
     normalised text of any of its own `dialogue` lines. This is the literal "dialogue leakage"
     case and it is precise, not heuristic.

- **[assumed] Negative cues are a separate field, exempt by design.**
  A render's negative prompt legitimately reads "no subtitles, no captions, no on-screen text" —
  which every lexical rule would flag. Rather than weaken the rules with negation detection,
  `Take.negative_prompt` is a distinct field that is never caption-checked, while
  `Take.resolved_visual_prompt` is. Concatenating the two would have made the invariant
  unenforceable at exactly the point it matters most.

- **[assumed] All models frozen, `extra="forbid"`.**
  Frozen serves Principle 4: a `Take` is a provenance record and must not be edited after the fact;
  the pipeline creates new objects rather than mutating. `extra="forbid"` means a model that
  hallucinates an extra field fails loudly at the boundary instead of having it silently dropped.

- **[assumed] `EvaluationCriterion` is a `StrEnum` with five members**, including
  `BURNED_IN_TEXT` as a first-class criterion. Scores are `0.0`–`1.0` where higher is better, so
  `BURNED_IN_TEXT = 1.0` means "no text on screen". A single `threshold` applies to all criteria in
  Phase 2; per-criterion thresholds can come later if the evaluator needs them.

- **[assumed] Shot duration is `float` seconds**, defaulting to `DEFAULT_SHOT_DURATION_SECONDS =
  12.0` in `schemas/constants.py`. Float rather than int because generators quantise to frame counts
  and 12.0 at 24fps is exact, but 12.5 must remain expressible.

## Context

### Mission principles in play

- **Principle 2 (caption safety is a data-contract invariant)** — this phase *is* that principle.
  The validator, its tests, and the separation of `negative_prompt` are the whole point.
- **Principle 4 (reproducibility)** — `Take` is the record that makes it true. If a field needed to
  regenerate a clip is missing here, it is missing everywhere.
- **Principle 5 (stages replaceable, contracts not)** — these models must not leak anything
  H3-specific. No field named after a vendor, no argument that only one generator understands.

### Stack pointers

- Pydantic v2, `model_config = ConfigDict(frozen=True, extra="forbid")`.
- mypy runs `--strict` over `src/` and `tests/`; the pydantic mypy plugin is enabled if needed to
  keep generated `__init__` signatures typed.
- ruff's `ANN` rules apply to tests, so every test function carries `-> None`.
- Python 3.12: use `StrEnum`, and PEP 695 syntax where it reads better.

### Out of scope, restated for the implementer

If you find yourself importing `httpx`, `pathlib` for I/O, or writing a `to_prompt()` method, the
phase has drifted.
