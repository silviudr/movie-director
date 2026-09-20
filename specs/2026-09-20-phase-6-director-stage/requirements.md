# Requirements: Phase 6 — Director Stage

> **Note on intake.** The user delegated approval ("you can auto approve"), so the Scope /
> Decisions / Context answers the `feature-spec` skill normally collects were decided
> autonomously and are recorded below as **[assumed]**.

## Scope

Raw script text becomes a validated `Scene` of sequential `Shot` objects. This is the first phase
where the caption-safety invariant and the model actually meet: the Director is the component most
likely to write dialogue into a visual prompt, and this is where that gets caught and corrected.

### In scope

| Module | Contents |
|---|---|
| `stages/errors.py` | `StageError`, `DirectorError` |
| `stages/prompts.py` | The system and user prompt templates |
| `stages/director.py` | `DraftShot` and friends (wire schemas), `Director` |

### Explicitly NOT in scope

- The Director is **run-level**, as Phase 3 established. It does not implement the per-shot `Stage`
  protocol and has no `StageState`. It produces the shot list the runner then consumes.
- No asset binding, no rendering — Phases 7 and 8.
- No composition root. Constructing a `Director` from `Settings` is Phase 10's job.

## Decisions

- **[assumed] A wire schema distinct from the domain model.** The model is asked for
  `DirectorResponse` containing `DraftShot` objects, which carry no `id` and no `index`. Making a
  language model invent stable identifiers and keep a contiguous index sequence is asking it to do
  bookkeeping it is bad at, when the caller can do it perfectly. `Shot` objects are assembled from
  the drafts with generated ids and indices.

- **[assumed] `DraftShot` carries the identical caption-safety invariants.** This is the important
  one. Because the draft validates exactly as the domain model does, a leak is caught *during
  adapter validation*, which means `VllmSchemaError.feedback` is produced automatically and the
  re-ask loop needs no special case. Assembly into `Shot` then cannot fail.
  - **Risk:** two copies of an invariant drift apart. Mitigated two ways — the leakage check is
    extracted into one shared function that both models call, and a test asserts `DraftShot` and
    `Shot` reject the same corpus of offending prompts.

- **[assumed] The JSON Schema cannot express caption safety, so the prompt must.** The constraint
  lives in Python validators and does not survive into `model_json_schema()`. The system prompt
  therefore states the separation rule explicitly, with examples. The validator remains the
  enforcement; the prompt is only there to make compliance likely on the first try.

- **[assumed] Bounded re-ask, distinct from the other two retry mechanisms.** There are now three,
  at three layers, and conflating them would be a mistake:

  | Layer | Mechanism | Retries what | Because |
  |---|---|---|---|
  | HTTP | `HttpRetrySettings` (Phase 5) | transport errors, 429, 5xx | the network blipped |
  | Director | `max_reask_attempts` (here) | a reply that failed validation | the model misread the brief |
  | Shot | `RetryPolicy` (Phase 3) | a rejected render | the seed was unlucky |

  A re-ask re-sends the conversation with the assistant's bad reply and the validation feedback
  appended, so the model sees exactly what it got wrong. Sending the same prompt again would be
  pointless.

- **[assumed] Prompts stay in code**, consistent with Phase 4's decision to keep them out of
  configuration: they carry the caption-safety contract and belong under version control.

- **[assumed] `Director` depends on `ChatClient`, not `VllmClient`.** Principle 5. Its tests drive
  a real `VllmClient` over `MockTransport`, so the whole path is exercised.

- **[found during validation] `VllmSchemaError` renamed to `SchemaValidationError`.** The manual
  check for vendor names in `stages/` caught the Director catching a class named after one
  server. "The reply did not satisfy the schema" is part of the `ChatClient` contract -- every
  implementation must raise it and stages branch on it -- so naming it after vLLM coupled the
  Director to vLLM through its error handling. The transport errors keep their `Vllm` prefix:
  only that client raises them and nothing branches on them.

## Context

### Mission principles in play

- **Principle 2 (caption safety)** — the phase exists to keep dialogue out of visual prompts at the
  point where a model is most likely to put it there. The rejection path is the headline test.
- **Principle 5** — the Director knows nothing about which model answers it.

### Refactor carried out here

`Shot`'s dialogue-leakage check is extracted from its validator into a module-level
`find_dialogue_leak(visual_prompt, lines)` in `schemas/shot.py`. Behaviour is unchanged and the
existing Phase 2 tests still pin it; the point is that `DraftShot` now calls the same function
rather than a second copy of it.

### Stack pointers

- `format_validation_feedback` is promoted from private to public in `adapters/vllm.py`, since the
  Director needs to format a feedback message for a failure it detects itself.
- Shot duration defaults to `DEFAULT_SHOT_DURATION_SECONDS`; the Director takes a target so Phase
  10 can pass the configured value.
