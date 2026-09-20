# Plan: Phase 6 — Director Stage

---

## Group 1: Shared Leakage Check

1. In `schemas/shot.py`, extract the body of `_dialogue_does_not_leak_into_visual_prompt` into a
   module-level `find_dialogue_leak(visual_prompt, lines) -> DialogueLine | None`, and have the
   validator call it. No behaviour change; the Phase 2 tests must still pass untouched.

2. Export `find_dialogue_leak` and `describe_dialogue_leak(line)` (the message text) from
   `schemas/__init__.py` so the wire schema can raise an identical error.

---

## Group 2: Errors

3. `stages/errors.py`:
   - `StageError(PipelineError)`
   - `DirectorError(StageError)` — carries `attempts` and `last_feedback`, and its message says how
     many re-asks were spent and what the model got wrong last

---

## Group 3: Prompts

4. `stages/prompts.py`:
   - `DIRECTOR_SYSTEM_PROMPT` — states the job, and the separation rule in full: what belongs in
     `visual_prompt`, what belongs in `dialogue`, what belongs in `sound`, with a correct and an
     incorrect example
   - `director_user_prompt(script_text, *, target_duration_seconds)` — the script plus the shot
     length target
   - `reask_prompt(feedback)` — wraps adapter feedback as a corrective turn

---

## Group 4: Wire Schemas and Director

5. `stages/director.py` wire models, frozen and `extra="forbid"`:
   - `DraftDialogueLine` — `character`, `text`
   - `DraftSoundCue` — `description`
   - `DraftShot` — `visual_prompt`, `dialogue`, `sound`, `characters`, `duration_seconds`
     - the same `assert_caption_safe` field validator as `Shot`
     - a model validator calling the shared `find_dialogue_leak`
     - a model validator requiring every speaker to appear in `characters`
   - `DirectorResponse` — `title`, `shots` (at least one)

6. `Director`:
   - `__init__(client: ChatClient, *, target_duration_seconds=DEFAULT_SHOT_DURATION_SECONDS,
     max_reask_attempts=2)`
   - `async def direct(script_text, *, scene_id) -> Scene`
   - builds the conversation, calls `complete_structured(..., DirectorResponse)`
   - on `VllmSchemaError`: if re-asks remain, append the assistant's raw content and a corrective
     user turn carrying the feedback, and try again; otherwise raise `DirectorError`
   - `VllmRequestError` propagates untouched — a dead endpoint is not something to re-ask about
   - assembles `Shot` objects with ids `f"{scene_id}-shot-{n:03d}"` and contiguous indices from 0
   - returns a `Scene` carrying the original `source_text`

---

## Group 5: Fixtures and Tests

7. `tests/fixtures/vllm/director_*.json` — a valid breakdown, one that leaks dialogue into a visual
   prompt, one with a screen-text directive, and one violating the wire schema outright.

8. `tests/test_director.py`, driving a real `VllmClient` over `MockTransport`:
   - a valid reply produces a `Scene` with contiguous indices and generated ids
   - the source text is preserved on the `Scene`
   - shot duration defaults to the configured target
   - **the headline test:** a first reply that leaks dialogue is rejected, a second valid reply is
     accepted, exactly two requests are made, and the second request's message list contains the
     validation feedback naming the leak
   - a screen-text directive is likewise rejected and re-asked
   - re-ask exhaustion raises `DirectorError` after exactly `max_reask_attempts + 1` requests, with
     `last_feedback` populated
   - `max_reask_attempts=0` means one request and no re-ask
   - a `VllmRequestError` propagates rather than being re-asked
   - an empty shot list is rejected by the wire schema
   - the outgoing system prompt states the separation rule

9. `tests/test_wire_schema_parity.py` — `DraftShot` and `Shot` reject the same corpus of offending
   visual prompts and the same dialogue-leak cases. This is the guard against the two copies of the
   invariant drifting apart.
