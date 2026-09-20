# Validation: Phase 4 — Configuration

## Automated

- [ ] `pytest`, `ruff check .`, `ruff format --check .`, `mypy` all exit 0

### Specific assertions required

- [ ] `Settings()` constructs with no config file and no environment set
- [ ] Precedence proven end to end: explicit override > env var > TOML > default
- [ ] A nested field is settable by env var (`MOVIE_DIRECTOR_VLLM__DIRECTOR__MODEL_ID`)
- [ ] `$MOVIE_DIRECTOR_CONFIG` is honoured; `./movie-director.toml` is discovered
- [ ] A named-but-missing config path **raises** rather than falling back to defaults
- [ ] Unknown TOML keys are rejected
- [ ] Range violations rejected: shot duration outside the Phase 2 bounds, `max_attempts=0`,
      `evaluation_threshold > 1`, non-positive timeouts
- [ ] `Settings` is frozen
- [ ] **`api_key` is redacted** in both `repr()` and `model_dump_json()`
- [ ] `shot_duration_seconds` defaults to `DEFAULT_SHOT_DURATION_SECONDS` — not a second literal
- [ ] `PipelineSettings.retry_policy()` returns a `RetryPolicy` with the configured `max_attempts`
- [ ] `check_local` reports one issue per missing binary / script / asset root, each with a remedy
- [ ] `check_endpoints` probes distinct base URLs once, and reports unreachable ones
- [ ] `assert_ready` raises naming every failing component; no-op when clean

## Manual

- [ ] `pipeline/` does not import `config/` — the runner still takes its policy as arguments
- [ ] Loading `Settings` performs no network or subprocess call; `grep` for `httpx`/`subprocess`
      in `settings.py` returns nothing
- [ ] Every default works on a machine that is not the GX10
- [ ] Preflight remedies are actionable — read one and ask "do I know what to do now?"
- [ ] The suite remains network-free: no test opens a socket
- [ ] `paths.asset_root` implies no directory layout beneath it (backlog question still open)

## Principle Check

- [ ] **Nothing machine-specific** — this is the phase that delivers it
- [ ] **No GPU required** — loading is pure; endpoint probes are opt-in and stubbed in tests
- [ ] **Reproducibility** — configuration is frozen for the life of a run
- [ ] **Narrow interfaces** — preflight returns data; only `assert_ready` raises
- [ ] **Caption safety** — *N/A.* Prompt templates deliberately excluded from config

## Constitution Consistency

- [ ] Runtime dependencies unchanged: `pydantic`, `pydantic-settings`, `httpx`
- [ ] No workflow-orchestration dependency (ADR-001)
- [ ] `DEFAULT_SHOT_DURATION_SECONDS` remains the single source; config overrides it
- [ ] Asset-store layout still undecided

## Definition of Done

All automated checks green, all manual checks confirmed, roadmap Phase 4 ticked and marked
`(Complete)`, `CHANGELOG.md` updated via the changelog skill, merged into `main` and pushed.
