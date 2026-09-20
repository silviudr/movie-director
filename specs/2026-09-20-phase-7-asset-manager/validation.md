# Validation: Phase 7 — Asset Manager

## Automated

- [ ] `pytest`, `ruff check .`, `ruff format --check .`, `mypy` all exit 0
- [ ] All Phase 3 context tests still pass after the `assets` field is added

### Specific assertions required

- [ ] `slugify` handles punctuation, case, and spacing (`"Dr. Evelyn Watts"` → `dr-evelyn-watts`)
- [ ] A directory named `Marlowe` resolves for character `"Marlowe"`
- [ ] All matching images resolve, sorted; unknown extensions ignored
- [ ] Digest is sha256 of file content; different content gives a different digest
- [ ] **The digest cache avoids re-reading an unchanged file**, and a changed file still hashes anew
- [ ] Missing directory / missing image / missing required voice each raise `AssetResolutionError`
      with a remedy naming what to create
- [ ] A speaking character requires a voice clip; a silent one does not
- [ ] A shot with no characters succeeds attaching nothing
- [ ] Digest keys contain kind, slug and filename
- [ ] **Through the Phase 3 runner**, an unresolvable character ends that shot `FAILED` while
      sibling shots reach `ACCEPTED`
- [ ] `assets` and `asset_digests` both survive `begin_attempt`

## Manual

- [ ] **No `runs/`, `takes/`, or output layout is created or implied** — the backlog question is
      still open and its trigger is still Phase 9
- [ ] `pipeline/` does not import `stages/`; `ResolvedAsset` lives in `schemas/`
- [ ] `AssetManagerStage` satisfies the `Stage` protocol and is not the `retry_entry`
- [ ] Error messages name the character, where it looked, and what to create
- [ ] No vendor or model name in `stages/assets.py`
- [ ] Suite opens no sockets and needs no GPU

## Principle Check

- [ ] **Reproducibility** — every bound file is hashed, and the digest reaches `Take`
- [ ] **No GPU required** — filesystem only, all under `tmp_path`
- [ ] **Narrow interfaces** — the stage implements `Stage` and knows nothing downstream
- [ ] **Nothing machine-specific** — the root comes from settings; no absolute paths in code
- [ ] **Caption safety** — *N/A.* No prompt handling here

## Constitution Consistency

- [ ] Runtime dependencies unchanged
- [ ] No workflow-orchestration dependency (ADR-001)
- [ ] `backlog/2026-09-20-asset-store-and-provenance.md` remains unresolved and untouched

## Definition of Done

All automated checks green, all manual checks confirmed, roadmap Phase 7 ticked and marked
`(Complete)`, `CHANGELOG.md` updated, merged into `main` and pushed.
