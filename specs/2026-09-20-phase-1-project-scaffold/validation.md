# Validation: Phase 1 — Project Scaffold

Implementation is complete and ready to merge when all of the following pass.

## Automated

- [ ] `pip install -e ".[dev]"` succeeds in a clean virtualenv on Python 3.12
- [ ] `pytest` exits 0
- [ ] `ruff check .` exits 0
- [ ] `ruff format --check .` exits 0
- [ ] `mypy` exits 0 with no errors (covering `src/movie_director` **and** `tests`)

### Specific assertions required

- [ ] `import movie_director` succeeds from an arbitrary working directory after install
- [ ] `movie_director.__version__` is defined and equals
      `importlib.metadata.version("movie-director")`
- [ ] All four subpackages import cleanly: `schemas`, `pipeline`, `adapters`, `stages`
- [ ] `src/movie_director/py.typed` exists and is included in the built wheel
- [ ] `pytest --collect-only -m gpu` collects **zero** tests and exits without error
- [ ] `pytest --strict-markers` accepts the `gpu` marker (i.e. it is registered, not ad hoc)
- [ ] `python -m build` (or `hatch build`) produces a wheel containing `movie_director/py.typed`

## Manual

- [ ] `pyproject.toml` runtime dependencies are exactly `pydantic`, `pydantic-settings`, `httpx` —
      nothing else crept into `[project] dependencies`
- [ ] Every `__init__.py` under `schemas/`, `pipeline/`, `adapters/`, `stages/` is genuinely empty —
      no stub classes, no `NotImplementedError`, no `TODO` comments
- [ ] `README.md` states plainly that the pipeline is not implemented yet, so no one clones this
      expecting a working tool
- [ ] `git log --follow docs/origin/green-field.txt` shows the file's pre-move history
- [ ] `.claude/skills/changelog/scripts/changelog.py` runs from the repo root without error
- [ ] `.gitignore` contains no entry for `runs/`, `assets/`, or any output directory

## Principle Check

From `specs/mission.md`. Items not applicable to this phase are marked and must stay that way —
if any becomes applicable, the scope has drifted.

- [ ] **No GPU required** — nothing in this phase makes the suite need a GPU, a network, or a model.
      The `gpu` marker is registered and deselected by default.
- [ ] **Nothing machine-specific** — no absolute paths, hostnames, usernames, or model names appear
      anywhere in `pyproject.toml`, the package, or the tests. `grep -rn "/home/"` returns hits
      only in `docs/origin/` (the transcript) and `specs/` (the plan records where the changelog
      skill was copied from) — never in shipped code or configuration.
- [ ] **Narrow interfaces** — *N/A by design.* No Protocols exist yet. If one appeared, this phase
      exceeded its scope (see `backlog/2026-09-20-generator-pluggability.md`).
- [ ] **Caption safety** — *N/A.* No schemas in this phase.
- [ ] **Reproducibility** — *N/A.* No artefacts produced in this phase.

## Constitution Consistency

- [ ] `specs/tech-stack.md` states Python **3.12+**, matching `requires-python` in `pyproject.toml`
- [ ] Tooling actually installed matches what `specs/tech-stack.md` names: ruff, mypy, pytest,
      pytest-asyncio — no substitutes, no additions
- [ ] No workflow-orchestration dependency appears anywhere (ADR-001)

## Definition of Done

All automated checks green on a clean Python 3.12 virtualenv, all manual checks confirmed, the
principle check has no unexpected applicable items, `specs/roadmap.md` Phase 1 items are ticked and
the heading marked `(Complete)`, `CHANGELOG.md` generated via the newly ported changelog skill, and
the branch merges cleanly into `main`.
