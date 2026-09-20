# Validation: Phase 2 — Data Contracts

## Automated

- [ ] `pytest` exits 0
- [ ] `ruff check .` exits 0
- [ ] `ruff format --check .` exits 0
- [ ] `mypy` exits 0 (strict, `src/movie_director` and `tests`)

### Specific assertions required

- [ ] A valid `Shot` survives `model_validate_json(shot.model_dump_json())` unchanged
- [ ] Every rule in `caption_safety.RULES` has at least one test that trips it **by name**
- [ ] Clean noir prompts trip **no** rule — specifically "a neon sign flickers above the door",
      "rain-slicked street reflects the streetlight", "the detective's office, blinds drawn"
- [ ] A `visual_prompt` containing its shot's own dialogue text is rejected, including when casing,
      punctuation, and whitespace differ from the `DialogueLine`
- [ ] A `DialogueLine` naming a character absent from `Shot.characters` is rejected
- [ ] `Shot` is frozen: assignment raises
- [ ] `Shot` forbids extra fields: an unknown key raises
- [ ] `Scene` rejects duplicate and non-contiguous shot indices
- [ ] `Take.resolved_visual_prompt` is caption-checked
- [ ] **`Take.negative_prompt` accepts "no subtitles, no captions, no on-screen text"** without
      raising — the exemption is deliberate and must be regression-tested
- [ ] `EvaluationReport.passed` is false when any score is below `threshold`
- [ ] `EvaluationReport` rejects duplicate criteria
- [ ] Scores outside `0.0`–`1.0` are rejected

## Manual

- [ ] `format_violations` output is genuinely instructive — read it and ask "could a model fix its
      output from this message alone?" It is fed back to the Director in Phase 6
- [ ] No module in `schemas/` imports `httpx`, performs I/O, or composes a model payload
- [ ] No field, enum member, or docstring in `schemas/` names a specific vendor or model
      (Principle 5) — grep for `h3`, `minimax`, `qwen`, `wan`, `hunyuan`
- [ ] `Take` carries everything needed to regenerate a clip: seed, model id, resolved prompt,
      asset digests. If something is missing, Principle 4 is already broken
- [ ] The comment on `negative_prompt` explains *why* it is exempt, not just that it is

## Principle Check

- [ ] **Caption safety** — enforced by the schema itself, in two layers, with tests for every rule
      and a false-positive guard. Composition still happens nowhere in `schemas/`
- [ ] **No GPU required** — no new test needs hardware or network
- [ ] **Reproducibility** — `Take` records seed, model id, resolved prompt, and input asset digests
- [ ] **Nothing machine-specific** — no paths, hosts, or model names hardcoded
- [ ] **Narrow interfaces** — *N/A by design.* Still no Protocols; Phase 3 introduces `Stage`

## Constitution Consistency

- [ ] Runtime dependencies unchanged: `pydantic`, `pydantic-settings`, `httpx`
- [ ] No workflow-orchestration dependency (ADR-001)
- [ ] `DEFAULT_SHOT_DURATION_SECONDS` is defined exactly once and imported everywhere else
- [ ] Neither open backlog question was resolved by this phase — `Take.asset_digests` stays a plain
      mapping that implies no on-disk layout

## Definition of Done

All automated checks green, all manual checks confirmed, `specs/roadmap.md` Phase 2 ticked and
marked `(Complete)`, `CHANGELOG.md` updated via the changelog skill, and the branch merges cleanly
into `main`.
