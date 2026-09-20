# Tech Stack

## Language & Runtime

- **Python 3.12+** — required for `asyncio.TaskGroup` and `StrEnum`; the 3.12 floor (rather
  than 3.11) buys PEP 695 type-parameter syntax and materially better error messages, at the
  cost of excluding some distro-default interpreters. Decided 2026-09-20 during Phase 1 intake.
- **`src/` layout** package `movie_director`, installed editable for development
- **uv** — dependency resolution and virtualenv management (`pip` remains a supported fallback;
  nothing in the project may *require* uv)

## Data Layer

- **Pydantic v2** — the pipeline's contracts, not merely validation
  - `Scene`, `Shot`, `Take`, `RenderResult`, `EvaluationReport` in `movie_director/schemas/`
  - **Caption-safety invariant:** `Shot.visual_prompt`, `Shot.dialogue`, and `Shot.sound` are
    distinct fields. A model validator rejects any `visual_prompt` containing quoted speech,
    subtitle/caption/text directives, or dialogue leakage. Composition into a model-ready payload
    happens only inside an adapter.
  - Shots are a fixed **12-second** target duration (configurable, but one number, defined once)
- **pydantic-settings** — all configuration from env/TOML; no hardcoded hosts or paths

## Orchestration  — *decided, see ADR below*

- **Plain `asyncio` + an explicit `StageState` enum + a small `Pipeline` runner.**
  No LangGraph, Prefect, Temporal, or Airflow.
  - `movie_director/pipeline/` holds the runner, the `Stage` protocol, and the retry policy
  - Each stage is an object implementing `async def run(self, ctx: ShotContext) -> StageResult`
  - Transitions are data (`StageState` → `StageState`), logged and assertable in tests
  - Retry policy is a first-class object, not a decorator sprinkled at call sites

## Model Serving (external services, not libraries we vendor)

| Stage | Model | Runtime | Interface |
|---|---|---|---|
| Director | Qwen 2.5 72B Instruct (4-bit) | vLLM | OpenAI-compatible HTTP |
| Asset Manager | Qwen 2.5 7B / 14B Instruct | vLLM | OpenAI-compatible HTTP |
| Generator | MiniMax H3 (~33B) | standalone PyTorch / Diffusers | subprocess |
| Evaluator | Qwen 2.5-VL 32B / 72B | vLLM | OpenAI-compatible HTTP |

vLLM hosts autoregressive (V)LMs only. Diffusion / flow-matching video models have a different
execution graph and memory model, so **H3 runs out-of-process** via a dedicated inference script
invoked as a subprocess. This split is architectural, not incidental.

## Adapters

- **httpx** (async) — the vLLM client in `movie_director/adapters/vllm.py`.
  Structured output via the server's JSON-schema/guided-decoding support, validated into Pydantic
  models on receipt. Explicit timeouts and bounded retries.
- **`asyncio.create_subprocess_exec`** — the H3 harness in `movie_director/adapters/h3.py`.
  No shell interpolation. Stdout/stderr captured and attached to failures.
- **ffmpeg** (external binary) — loudness normalisation (EBU R128) and final stitching, in
  `movie_director/adapters/ffmpeg.py`. Invoked as a subprocess; presence probed at startup.

Every adapter sits behind a Protocol with a mock implementation used by the test suite.

## Testing

- **pytest** + **pytest-asyncio** — `tests/` mirrors the package layout
- **Mocked payload fixtures** — canned vLLM JSON responses and fake H3 output files live in
  `tests/fixtures/`; the entire state machine, retry logic, and failure paths are exercised with
  zero GPU and zero network
- GPU-dependent tests are marked `@pytest.mark.gpu` and deselected by default

## Tooling

- **ruff** — lint and format (one tool, no black/isort split)
- **mypy** — strict on `movie_director/`
- CLI via **argparse** (stdlib) — keeps installed runtime dependencies to `pydantic`,
  `pydantic-settings`, and `httpx`

## Target Hardware (reference, not requirement)

ASUS GX10, 128 GB unified memory. A 70B-class model at 4-bit occupies ~40–45 GB, leaving room to
co-resident the vision model. The software must not assume this box — it is the machine the
reference configuration was tuned on.

---

## ADR-001: Plain asyncio over a workflow framework

**Status:** Accepted (2026-09-20)

**Context.** The pipeline is a five-stage sequential state machine with exactly one cyclic edge:
a failed continuity evaluation reseeds and re-renders a shot. Shots are independent of one another
and can run concurrently; stages within a shot cannot.

**Decision.** Drive it with stdlib `asyncio` and an explicit state enum.

**Why.**
- The graph is linear with one retry loop. LangGraph's branching, checkpointing, and message-passing
  machinery buys nothing here and costs a large dependency plus its own failure modes.
- Open-source audience: `pip install movie-director` should not drag in a workflow engine, a
  scheduler daemon, or a database.
- An explicit enum makes transitions directly assertable — which is precisely what Principle 3
  (prove the state machine before spending GPU time) requires.
- Durable execution across process restarts is not a requirement. A render run is minutes-to-hours
  on one machine, and reproducibility comes from recorded seeds, not from a resumable workflow log.

**Rejected.** LangGraph (weight and churn for branching we don't have); Prefect/Temporal (server
infrastructure for a single-box tool); Airflow (wrong granularity entirely); bare `await` chains
with no state enum (untestable transitions — this is the trap we're avoiding).

**Revisit if.** Shot-level durable resume across restarts becomes a real requirement, or the graph
grows genuine conditional branching beyond the single retry edge.

---

## Gaps / Future Considerations

Deliberately **not** decided in this constitution — captured as research notes in `backlog/`:

- **Generator pluggability** — whether a `VideoGenerator` Protocol is introduced so Wan 2.1 or
  HunyuanVideo can substitute for MiniMax H3. Currently H3 is assumed.
  See `backlog/2026-09-20-generator-pluggability.md`.
- **Artefact indexing** — the on-disk *layout* was settled in Phase 8
  (`<output_root>/runs/<run-id>/shots/<shot-id>/takes/<seed>/`, implemented in
  `movie_director.storage`). Whether a SQLite manifest is needed to *query* across runs is still
  open. See `backlog/2026-09-20-asset-store-and-provenance.md`.
- **Character LoRA training** — rank 8–16 adapters on attention q/k/v/o projections, ~15–25
  captioned images per character, trained with Kohya or Diffusers. Out of scope until the base
  generation path is proven.
- **Voice consistency** — passing short isolated reference clips per character to lock vocal tone
  across takes. Depends on H3's actual reference-audio interface.
- **CI** — no pipeline defined. The mocked suite is CI-able by construction (no GPU); wiring it up
  is deferred to the open-source readiness phase.
