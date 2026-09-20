# Plan: Phase 1 — Project Scaffold

Seven task groups. Groups 1–4 are the package itself; 5–7 are repo hygiene and tooling. Each group
is independently implementable and leaves the tree in a working state.

---

## Group 1: Package Skeleton

1. Create the `src/` layout:
   - `src/movie_director/__init__.py` — defines `__version__ = "0.1.0"` and nothing else
   - `src/movie_director/py.typed` — empty PEP 561 marker file
   - `src/movie_director/schemas/__init__.py`
   - `src/movie_director/pipeline/__init__.py`
   - `src/movie_director/adapters/__init__.py`
   - `src/movie_director/stages/__init__.py`

2. All subpackage `__init__.py` files are empty. **No placeholder classes, no `NotImplementedError`
   stubs, no `TODO` comments describing future contents.** The directory names carry the intent.

---

## Group 2: Build Configuration

3. `pyproject.toml` — `[build-system]` and `[project]`:
   - `requires = ["hatchling"]`, `build-backend = "hatchling.build"`
   - `name = "movie-director"`, `requires-python = ">=3.12"`
   - Version single-sourced: `[tool.hatch.version] path = "src/movie_director/__init__.py"`
   - `[tool.hatch.build.targets.wheel] packages = ["src/movie_director"]`
   - Runtime dependencies: `pydantic>=2`, `pydantic-settings>=2`, `httpx>=0.27`
   - `[project.optional-dependencies] dev` = `pytest`, `pytest-asyncio`, `ruff`, `mypy`
   - Description, licence, and `Programming Language :: Python :: 3.12` classifier

4. Verify the install path works with plain pip, not only uv:
   - `pip install -e ".[dev]"` succeeds
   - `python -c "import movie_director; print(movie_director.__version__)"` succeeds

---

## Group 3: Lint & Type Configuration

5. `[tool.ruff]` in `pyproject.toml`:
   - `target-version = "py312"`, `line-length = 100`
   - `[tool.ruff.lint] select` = `E`, `W`, `F`, `I`, `N`, `UP`, `ANN`, `ASYNC`, `S`, `B`, `A`, `C4`,
     `PT`, `SIM`, `TID`, `PTH`, `RUF`
   - `[tool.ruff.lint.per-file-ignores]` — `"tests/*" = ["S101"]` so `assert` is permitted
   - Confirm `ruff check .` and `ruff format --check .` are both clean

6. `[tool.mypy]` in `pyproject.toml`:
   - `strict = true`, `warn_unreachable = true`, `python_version = "3.12"`
   - `files = ["src/movie_director", "tests"]` — tests are type-checked too
   - Confirm `mypy` reports no errors

---

## Group 4: Test Harness

7. `[tool.pytest.ini_options]` in `pyproject.toml`:
   - `testpaths = ["tests"]`
   - `asyncio_mode = "strict"`
   - `markers = ["gpu: requires a GPU and live model weights (deselected by default)"]`
   - `addopts = "-m 'not gpu' --strict-markers"`

8. `tests/__init__.py` and `tests/test_smoke.py`:
   - `test_version_matches_distribution_metadata() -> None` — asserts
     `importlib.metadata.version("movie-director") == movie_director.__version__`
   - Fully annotated, passes `mypy --strict`

9. Confirm the marker actually works: `pytest --collect-only -m gpu` collects zero tests, and
   `pytest` exits 0.

---

## Group 5: Repo Hygiene

10. `.gitignore` — Python standard set: `__pycache__/`, `*.py[cod]`, `.venv/`, `venv/`,
    `*.egg-info/`, `dist/`, `build/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`,
    `.coverage`. **Do not** add entries for `runs/`, `assets/`, or any output directory — that
    layout is an open question in `backlog/`, and guessing at it here pre-empts the decision.

11. `README.md` stub:
    - One-paragraph description drawn from `specs/mission.md`
    - Requirements: Python 3.12+, ffmpeg
    - Install: `pip install -e ".[dev]"`
    - Run the checks: `pytest`, `ruff check .`, `mypy`
    - A "Status" line stating plainly that this is Phase 1 of 12 and the pipeline does not exist yet
    - Pointer to `specs/` for the constitution

---

## Group 6: Origin Transcript

12. `git mv green-field.txt docs/origin/green-field.txt` (creating `docs/origin/`), so the file's
    history is preserved rather than showing as a delete plus an add.

13. Add `docs/origin/README.md` — two sentences explaining that this is the unedited conversation
    the architecture came out of, kept for provenance, and that `specs/` supersedes it wherever the
    two disagree.

---

## Group 7: Changelog Skill

14. Port the course skill into `.claude/skills/changelog/`:
    - `SKILL.md` and `scripts/changelog.py` copied from the DeepLearning.AI Spec-Driven
      Development course companion repo (`skills/changelog/`)
    - The script is project-agnostic (pure `git log` parsing) — copy it unmodified

15. Adjust `SKILL.md` only where it names the project or its commands; leave the documented
    behaviour and output format intact.

16. Do **not** generate `CHANGELOG.md` yet. It is generated from the skill immediately before this
    branch merges, which is also the first real exercise of the skill.
