# Requirements: Phase 1 — Project Scaffold

## Scope

An installable, lintable, type-checked, testable **empty** package. This phase builds no pipeline
behaviour whatsoever. Its only job is to make every subsequent phase's validation command
meaningful: after Phase 1, `pytest`, `ruff check`, and `mypy` are the gates, and they are green.

### In scope

| Deliverable | Detail |
|---|---|
| `pyproject.toml` | hatchling build backend, `src/` layout, `requires-python = ">=3.12"`, runtime deps pinned, dev extras, and all tool configuration |
| Package skeleton | `src/movie_director/` with empty `schemas/`, `pipeline/`, `adapters/`, `stages/` subpackages |
| `py.typed` | PEP 561 marker — the package ships its types to consumers |
| Lint & type config | ruff (broad ruleset) and mypy (`strict`) configured and clean on the tree |
| Test harness | pytest + pytest-asyncio wired; `gpu` marker registered and deselected by default; one real smoke test |
| Repo hygiene | `.gitignore`, `README.md` stub |
| `changelog` skill | Ported from the course into `.claude/skills/changelog/` |
| Origin transcript | `green-field.txt` moved to `docs/origin/green-field.txt` |

### Explicitly NOT in scope

- **No Protocols, ABCs, or interface stubs.** Not for `Stage`, not for the vLLM client, not for the
  generator. Interfaces get designed in the phase that has a caller for them.
- No `Scene`/`Shot`/`Take` models — that is Phase 2.
- No `StageState` enum or `Pipeline` runner — that is Phase 3.
- No configuration loading — that is Phase 4. `pyproject.toml` is build config, not app config.
- No CLI entry point — that is Phase 10.
- No CI workflow — that is Phase 12.

## Decisions

- **Build backend: hatchling.** PEP 517 standard, no lockfile lock-in, version single-sourced from
  `movie_director/__init__.py`. `uv` is the recommended dev workflow, but nothing may *require* it:
  `pip install -e ".[dev]"` must work.

- **Python floor raised to 3.12** (was 3.11 in the constitution; `specs/tech-stack.md` amended in
  this branch). Buys PEP 695 type-parameter syntax and better error messages. Accepts that some
  distro-default interpreters are excluded.

- **Strict everywhere.** `mypy --strict` covers `src/movie_director/` **and** `tests/`, and ruff runs
  a broad ruleset over both. Rationale: until Phase 11 the mocked fixtures *are* the verification
  story, so typed tests are what stop mocks from drifting away from the real schemas.
  - **Accepted cost:** with `ANN` enabled, every test function needs an explicit `-> None`, and
    fixtures need annotated returns. This is deliberate friction, not an oversight.
  - `S` (bandit) rules are relaxed for `tests/` only — `assert` is the point of a test file.

- **One trivial test, but a real one.** The smoke test asserts that the installed distribution
  version matches `movie_director.__version__`. This proves the package actually installed, that the
  `src/` layout resolves, and that version single-sourcing works — rather than asserting `True`.

- **pytest-asyncio in `strict` mode.** Async tests carry an explicit `@pytest.mark.asyncio`. Consistent
  with the project's preference for explicit over implicit, even though `auto` mode is less typing.

- **`gpu` marker exists from day one**, registered in `pyproject.toml` with `addopts = "-m 'not gpu'"`.
  Nothing is marked yet. It exists now so that Phase 11 has nowhere to put an unmarked GPU test.

- **Origin transcript preserved, relocated.** The `green-field.txt` conversation is the record of how
  this architecture was arrived at and stays in version control, but it is not project documentation
  and does not belong at the repo root. It moves to `docs/origin/` via `git mv` so history follows.

## Context

### Mission principles in play

- **Principle 3 (prove the state machine before GPU):** the `gpu` marker and default deselection are
  the mechanism that keeps this enforceable for ten phases.
- **Open-source audience:** `pip` must work, nothing may be hardcoded to one machine, and
  `pip install -e ".[dev]" && pytest` is the entire contributor onboarding path.
- **Principle 5 (stages replaceable, contracts not):** argues *against* writing interfaces now. A
  Protocol with zero implementations is a guess. This is why the scope excludes them.

### Stack pointers

- Runtime dependencies are exactly `pydantic`, `pydantic-settings`, `httpx` (`specs/tech-stack.md`).
  Everything else is a dev extra. Adding a runtime dependency needs explicit user approval.
- **ADR-001 holds:** no workflow framework. Nothing in this phase should hint at one.
- CLI will be stdlib `argparse` — so no CLI framework appears in dependencies now or later.

### Relevant backlog notes

Neither open question is touched by this phase, and neither should be resolved by it:

- `backlog/2026-09-20-generator-pluggability.md` — deliberately why no `VideoGenerator` Protocol
  appears in the skeleton.
- `backlog/2026-09-20-asset-store-and-provenance.md` — no `runs/` or asset-root layout is created
  here; `.gitignore` should not presume one either.
