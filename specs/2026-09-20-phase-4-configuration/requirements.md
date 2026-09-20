# Requirements: Phase 4 — Configuration

## Scope

One typed settings object that every later phase reads from, so nothing is hardcoded to one
machine. Phase 2 deferred the shot-duration target here; Phase 3 built a `RetryPolicy` and a
concurrency bound that currently have to be constructed by hand. This phase makes all of it
configurable without making any of it vague.

### In scope

| Module | Contents |
|---|---|
| `config/settings.py` | `Settings` and its nested sections; layering and precedence |
| `config/preflight.py` | On-demand liveness checks and their remedies |
| `config/errors.py` | `ConfigurationError` |

Sections: `vllm` (per role: base URL, model id, optional API key, timeout), `generator` (script
path, interpreter, model id, timeout), `paths` (ffmpeg, ffprobe, asset root, output root),
`pipeline` (shot duration, max attempts, max concurrent shots, evaluation threshold).

### Explicitly NOT in scope

- No adapter uses these settings yet — Phase 5 onward.
- No asset-store layout. `paths.asset_root` and `paths.output_root` are roots and nothing more;
  what goes underneath them is still open in `backlog/2026-09-20-asset-store-and-provenance.md`.
- No prompt templates. They carry the caption-safety contract and stay version-controlled code.

## Decisions

All three questions were put to the user; all three took the recommended option.

- **Config owns external resources *and* policy knobs.** Shot duration, `max_attempts`,
  `max_concurrent_shots`, and the evaluation threshold live in config, because those are exactly
  the values that get tuned repeatedly once real renders start at Phase 11, and a tuning
  experiment should not be a code edit.

- **Precedence: explicit arguments > environment > TOML file > defaults.** The file is found at
  `$MOVIE_DIRECTOR_CONFIG`, else `./movie-director.toml` if it exists, else there is none and
  defaults apply. Environment variables use the `MOVIE_DIRECTOR_` prefix with `__` as the nesting
  delimiter, so `MOVIE_DIRECTOR_VLLM__DIRECTOR__MODEL_ID` reaches the nested field. Standard
  twelve-factor behaviour: a container or CI run overrides without rewriting files.

- **Shape at load, probes on demand.** Constructing `Settings` validates types, ranges, and
  required fields, and touches nothing outside the process. A separate `preflight()` performs the
  liveness checks — ffmpeg and ffprobe resolvable, generator script present, asset root readable,
  vLLM endpoints answering — and returns structured issues. The test suite never calls the
  endpoint probe, which is what keeps it network-free through Phase 10.

### Consequent design choices

- **`Settings` is frozen**, like everything else in this codebase. A run's configuration must not
  drift halfway through it.
- **API keys are `SecretStr`.** They are the only credential-shaped value in the project, and
  `repr` of a settings object ends up in logs and error messages.
- **`DEFAULT_SHOT_DURATION_SECONDS` stays the default**, imported from `schemas/constants.py`.
  Phase 2 made that the single source; config supplies an override, it does not become a second
  source of truth.
- **`preflight()` reports rather than raises.** It returns a list of `PreflightIssue`, each naming
  the component, what is wrong, and the remedy. `assert_ready()` is the raising convenience.
  Reporting all problems at once beats fixing them one restart at a time.
- **Defaults name the reference models** (Qwen 2.5 for the language roles). Naming a vendor is
  forbidden in `pipeline/` and `schemas/` by Principle 5; config is precisely where that
  information belongs, and `specs/tech-stack.md` already pins these choices.

## Context

### Mission principles in play

- **Open-source audience** — this is the phase that makes "clone it and point it at your own box"
  true. Every default must work on a machine that is not the GX10, or fail with a message that
  says what to set.
- **Principle 3** — loading must stay pure. The moment `Settings()` touches the network, the suite
  needs mocking to construct a config object at all.
- **Principle 5** — `pipeline/` must not import config. The runner takes its policy as arguments;
  wiring happens at the composition root in Phase 10.

### Stack pointers

- `pydantic-settings` is already a runtime dependency; no new ones.
- `tomllib` is stdlib on Python 3.12.
- `shutil.which` for binary resolution — no subprocess needed to check presence.
