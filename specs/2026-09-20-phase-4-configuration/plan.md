# Plan: Phase 4 — Configuration

---

## Group 1: Errors

1. `config/errors.py` — `ConfigurationError(PipelineError)`. Reusing the pipeline base keeps a
   single exception root for the application.

---

## Group 2: Settings

2. `config/settings.py` nested sections, each frozen with `extra="forbid"`:
   - `VllmRoleSettings` — `base_url: AnyHttpUrl`, `model_id: str`, `api_key: SecretStr | None`,
     `timeout_seconds: float > 0`
   - `VllmSettings` — `director`, `asset_manager`, `evaluator`, each a `VllmRoleSettings` with
     defaults pointing at `http://localhost:8000/v1`
   - `GeneratorSettings` — `script_path: Path`, `python_executable: Path`, `model_id: str`,
     `timeout_seconds: float > 0`
   - `PathSettings` — `ffmpeg`, `ffprobe`, `asset_root`, `output_root`
   - `PipelineSettings` — `shot_duration_seconds` (bounded by the Phase 2 constants),
     `max_attempts >= 1`, `max_concurrent_shots >= 1`, `evaluation_threshold` in 0..1
   - `PipelineSettings.retry_policy()` returns a Phase 3 `RetryPolicy`

3. `Settings(BaseSettings)` — frozen, `env_prefix="MOVIE_DIRECTOR_"`, `env_nested_delimiter="__"`,
   `extra="forbid"`, holding the four sections.

4. `settings_customise_sources` ordering: init args, environment, TOML file, defaults.

5. `resolve_config_path(explicit=None) -> Path | None` — explicit argument, else
   `$MOVIE_DIRECTOR_CONFIG`, else `./movie-director.toml` if it exists, else `None`. An explicit or
   env-named path that does not exist is an error, not a silent fallback: a typo in a config path
   must not quietly produce a defaults-only run.

6. `load_settings(config_path=None, **overrides) -> Settings` — resolves the path, binds it as the
   TOML source, applies overrides at highest precedence.

---

## Group 3: Preflight

7. `config/preflight.py`:
   - `PreflightIssue` — frozen dataclass: `component`, `detail`, `remedy`
   - `check_local(settings) -> list[PreflightIssue]` — no network: ffmpeg and ffprobe resolvable
     via `shutil.which` or as absolute paths, generator script exists, asset root exists
   - `async def check_endpoints(settings, *, client=None) -> list[PreflightIssue]` — GET `/models`
     per distinct vLLM base URL, short timeout, issue per unreachable endpoint
   - `async def preflight(settings, *, include_endpoints=True) -> list[PreflightIssue]`
   - `assert_ready(issues) -> None` — raises `ConfigurationError` listing every issue with its
     remedy
   - Distinct base URLs are probed once even when three roles share one endpoint

8. `config/__init__.py` re-exports with `__all__`.

---

## Group 4: Tests

9. `tests/test_settings.py`:
   - defaults construct with no file and no environment
   - TOML values override defaults
   - environment overrides TOML, including a nested field via `__`
   - explicit `load_settings(**overrides)` beats environment
   - `$MOVIE_DIRECTOR_CONFIG` is honoured
   - `./movie-director.toml` is discovered from the working directory
   - a non-existent explicit path raises; a non-existent `$MOVIE_DIRECTOR_CONFIG` raises
   - unknown keys in TOML are rejected (`extra="forbid"`)
   - out-of-range values rejected: duration outside the Phase 2 bounds, `max_attempts=0`,
     threshold above 1, non-positive timeouts
   - `Settings` is frozen
   - `api_key` does not appear in `repr` or `model_dump_json()` output
   - `retry_policy()` returns a `RetryPolicy` carrying the configured `max_attempts`
   - `shot_duration_seconds` defaults to `DEFAULT_SHOT_DURATION_SECONDS`

10. `tests/test_preflight.py`:
    - `check_local` clean when ffmpeg/ffprobe resolve and paths exist (use `tmp_path`)
    - an issue per missing binary, missing generator script, missing asset root
    - each issue carries a non-empty remedy
    - `check_endpoints` with a stub client: all-reachable, one unreachable, and distinct URLs
      probed once
    - `assert_ready` raises `ConfigurationError` naming every component, and is a no-op when clean
    - no test performs real network I/O

11. All tests use `monkeypatch` for environment and `tmp_path` for files — no global state left
    behind, no reliance on the developer's machine.
