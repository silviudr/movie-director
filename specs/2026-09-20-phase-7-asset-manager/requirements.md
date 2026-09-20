# Requirements: Phase 7 — Asset Manager

## Scope

Every shot arrives at the generator carrying the reference images and voice clips for the
characters in it, plus a digest of each so a rerun can prove it used the same files.

This is the first component that touches the filesystem.

### In scope

| Module | Contents |
|---|---|
| `schemas/assets.py` | `AssetKind`, `ResolvedAsset`, `CharacterAssets` — data contracts |
| `stages/assets.py` | `AssetLibrary` (resolution), `AssetManagerStage` (the `Stage`) |
| `pipeline/context.py` | additive: `ShotContext.assets` |

### Explicitly NOT in scope

- **The output-layout question stays open.** `backlog/2026-09-20-asset-store-and-provenance.md`
  asks how *runs, takes, seeds and scores* are laid out and indexed. This phase defines only where
  the user's **input** material lives. Nothing here may create a `runs/` or `takes/` structure, and
  its recorded decision trigger remains Phase 9.
- No LoRA training, no voice cloning — those consume these assets, later and elsewhere.
- No image or audio decoding. Files are located, hashed, and passed on as paths.

## Decisions

All three questions were put to the user; all three took the recommended option.

- **Directory per character.** `assets/characters/<slug>/` holding reference images and voice
  clips, matched by file extension. Character names from the script are slugified
  (`"Dr. Evelyn Watts"` → `dr-evelyn-watts`) and directory names are slugified the same way before
  matching, so `Marlowe/`, `marlowe/` and `MARLOWE/` all resolve. Clone, drop files in, run — no
  manifest to keep in sync, which is what suits the open-source audience.

- **A missing asset fails that shot; the run continues.** The stage raises, Phase 3's runner
  records a `StageExecutionError` and marks the shot `FAILED`, and the remaining shots still
  render. Consistent with the failure policy chosen in Phase 3.

- **A reference image is always required; a voice clip only for characters who speak in that
  shot.** A character can stand in the background of a shot without a line, and requiring a voice
  recording for them would be friction with no payoff. Speakers are read from `Shot.dialogue`,
  which Phase 2 already guarantees is a subset of `Shot.characters`.

### Consequent design choices

- **`ResolvedAsset` lives in `schemas/`, not `stages/`.** `ShotContext` has to carry the resolved
  paths — Phase 8 needs actual files to hand the generator, not just digests — and `pipeline/`
  must not import `stages/`. Putting the data contract in `schemas/` keeps the dependency
  direction one-way.

- **`ShotContext` gains `assets`, and `begin_attempt` preserves it** alongside `asset_digests`. A
  retry reseeds a render; the bound assets were never the reason a take was rejected.

- **Digests are sha256 of file content, cached per library instance** keyed by path, size and
  mtime. A twelve-shot scene may name the same character ten times, and re-reading a reference
  image ten times per run is waste. Content hashing rather than size+mtime alone because
  Principle 4 asks whether a rerun used the *same file*, not a file that looks similar.

- **Digest keys are human-readable**: `"{kind}:{slug}:{filename}"`. They end up in `Take`
  provenance, where a person debugging a drifted character should be able to read them.

- **All matching files are resolved, sorted by name** — not just the first. Multiple reference
  images per character genuinely help identity consistency, and sorting makes the set deterministic.

## Context

### Mission principles in play

- **Principle 4 (reproducibility)** — this is where asset digests enter the record. If the manager
  binds a file without hashing it, `Take` cannot prove which one it used.
- **Principle 5** — `AssetManagerStage` implements the Phase 3 `Stage` protocol and knows nothing
  about the generator that will consume its output.

### Stack pointers

- `paths.asset_root` from Phase 4 supplies the root; the characters subdirectory is a constant.
- `AssetManagerStage` occupies `StageState.BINDING_ASSETS`, is not `exclusive`, and is not the
  `retry_entry` — it sits upstream of it, which is why Phase 3's test asserts it runs once across
  two attempts.
