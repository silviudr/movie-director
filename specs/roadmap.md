# Roadmap

Phases are intentionally small — each should be implementable in one focused session, on its own
branch, and be independently mergeable.

**Phases 1–10 require no GPU.** The entire state machine is proven against mocked adapters before
any weights are loaded (Principle 3). Phase 11 is the first time real hardware is touched.

---

## Phase 1: Project Scaffold (Complete)

**Goal:** An installable, lintable, testable empty package.

- [x] `pyproject.toml` — package metadata, `src/` layout, pinned runtime deps (pydantic, pydantic-settings, httpx)
- [x] `movie_director/` package skeleton with `schemas/`, `pipeline/`, `adapters/`, `stages/`
- [x] ruff + mypy configuration, both clean on the empty tree
- [x] pytest + pytest-asyncio wired; one trivial passing test
- [x] `.gitignore`, `README.md` stub, `gpu` pytest marker registered and deselected by default

---

## Phase 2: Data Contracts (Complete)

**Goal:** The schemas the whole pipeline is built on, with the caption-safety invariant enforced.

- [x] `Scene`, `Shot`, `Take`, `RenderResult`, `EvaluationReport` Pydantic models
- [x] `Shot` separates `visual_prompt`, `dialogue`, and `sound` as distinct fields
- [x] Validator rejects dialogue leakage into `visual_prompt` (quoted speech, caption/subtitle/text directives)
- [x] Shot duration target (12s) defined once, configurable
- [x] `Take` records seed, model id, resolved prompt, and input asset digests
- [x] Tests: valid shots round-trip; every leakage pattern is rejected with a useful message

---

## Phase 3: Pipeline State Machine (Complete)

**Goal:** The runner and its transitions, with stub stages. No models involved.

- [x] `StageState` enum and the legal transition table
- [x] `Stage` protocol — `async def run(ctx: ShotContext) -> StageResult`
- [x] `Pipeline` runner driving stages in sequence per shot, shots concurrently
- [x] `RetryPolicy` object: bounded retries, reseed-on-failure, terminal failure state
- [x] Structured stage-scoped errors (stage, shot id, cause)
- [x] Tests: happy path, each failure path, retry exhaustion, transition log assertions

---

## Phase 4: Configuration (Complete)

**Goal:** Nothing hardcoded to one machine.

- [x] `pydantic-settings` config: vLLM endpoints per role, model ids, H3 script path, ffmpeg path, asset roots
- [x] Layered TOML file + environment variable override
- [x] Startup validation with actionable messages for missing/unreachable settings
- [x] Tests: layering precedence, validation failures

---

## Phase 5: vLLM Adapter (Complete)

**Goal:** One async client for all three language/vision roles.

- [x] `httpx` async client against the OpenAI-compatible endpoint
- [x] Structured output request + validation of the response into a Pydantic model
- [x] Explicit timeouts, bounded retries, typed errors
- [x] Multimodal (image) request support for the Evaluator's later use
- [x] Mock implementation + canned response fixtures in `tests/fixtures/`
- [x] Tests: success, malformed JSON, schema violation, timeout, HTTP error

---

## Phase 6: Director Stage (Complete)

**Goal:** Raw script text becomes a validated list of `Shot` objects.

- [x] Prompt template instructing strict separation of visual / dialogue / sound
- [x] Script text → `Scene` → sequential 12-second `Shot` list via the vLLM adapter
- [x] Re-ask on validation failure (bounded), with the validation error fed back to the model
- [x] Tests against mocked responses, including one that leaks dialogue and must be rejected and retried

---

## Phase 7: Asset Manager Stage (Complete)

**Goal:** Every shot carries its character references and voice clips.

- [x] Resolve characters named in a shot to reference images and voice clips
- [x] Attach resolved assets + their digests to the shot context
- [x] Clear failure when a referenced character has no assets
- [x] Tests with a fixture asset tree

---

## Phase 8: Generator Adapter & Stage (Complete)

**Goal:** Produce a clip — still entirely mocked.

- [x] H3 subprocess harness: `create_subprocess_exec`, no shell, captured stdout/stderr
- [x] Compose the model payload from separated prompt/dialogue/sound fields at the adapter boundary
- [x] Negative cues against on-screen text
- [x] Seed threading from `RetryPolicy` into the invocation
- [x] Generator stage producing a `RenderResult`
- [x] Mock harness writing fake output files; tests cover non-zero exit, missing output, timeout

---

## Phase 9: Evaluator Stage (Complete)

**Goal:** Catch character drift and artefacts, and trigger reseeded retries.

- [x] Keyframe extraction from a rendered clip (ffmpeg)
- [x] Qwen 2.5-VL scoring of keyframes against character references, via the vLLM adapter
- [x] `EvaluationReport` with per-criterion scores and a threshold decision
- [x] Burned-in-text detection as an explicit criterion
- [x] Failure routes back through `RetryPolicy` with a new seed
- [x] Tests: pass, fail-then-pass, fail-until-exhausted

---

## Phase 10: Post-Production & CLI (Complete)

**Goal:** A complete mocked end-to-end run from the command line.

- [x] ffmpeg loudness normalisation (EBU R128) per accepted clip
- [x] Stitch accepted clips into the final reel
- [x] argparse CLI: run a script end-to-end, resume, inspect a run
- [x] End-to-end test: script text → final reel, all adapters mocked, including one forced retry
- [x] README documents the no-GPU run

---

## Phase 11: Hardware Bring-Up (Complete)

**Goal:** First real run on the GX10. The first phase that needs a GPU.

- [x] vLLM serving configuration for Qwen 2.5 72B and Qwen 2.5-VL
- [x] Real H3 inference script wired to the subprocess harness
- [x] `@pytest.mark.gpu` integration tests
- [x] Record what actually differed from the mocks and fix the mocks to match
- [x] One complete noir shot rendered, evaluated, and normalised

---

## Phase 12: Open-Source Readiness

**Goal:** A stranger can clone it and get green.

> The GitHub repository is **private** until this phase. Flipping it public is the last item here,
> once the install story, CI, and example project actually work — the README currently tells a
> visitor the pipeline does not exist yet, and that should stop being the first thing they read.

- [ ] README: install, configure, mocked run, real run
- [ ] Example project (script + asset tree) checked in
- [ ] CI running the non-GPU suite
- [ ] CHANGELOG generated from history
- [ ] Contribution notes covering the stage/adapter extension points
- [ ] Flip the GitHub repository from private to public
