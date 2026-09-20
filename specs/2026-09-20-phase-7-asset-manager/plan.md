# Plan: Phase 7 — Asset Manager

---

## Group 1: Asset Contracts

1. `schemas/assets.py`:
   - `AssetKind(StrEnum)` — `REFERENCE_IMAGE`, `VOICE_CLIP`
   - `ResolvedAsset` — frozen: `character`, `kind`, `path: Path`, `digest: str`;
     `digest_key` property returning `"{kind}:{slug}:{filename}"`
   - `CharacterAssets` — frozen: `character`, `slug`, `images`, `voices`;
     `all_assets` property
   - `slugify(name) -> str` — lowercase, non-alphanumeric to hyphen, collapse, strip

2. Export from `schemas/__init__.py`.

---

## Group 2: Context Field

3. `pipeline/context.py`: add `assets: tuple[ResolvedAsset, ...] = ()`, accept it in
   `with_artifacts`, and preserve it in `begin_attempt` alongside `asset_digests`.

4. Extend the Phase 3 context tests to cover the new field's retry behaviour.

---

## Group 3: Resolution

5. `stages/assets.py` — `AssetResolutionError(StageError)` carrying `character`, `searched`, and a
   remedy naming the directory to create.

6. `AssetLibrary`:
   - `__init__(root: Path, *, image_suffixes=..., audio_suffixes=...)`
   - `characters_dir` = `root / "characters"`
   - `_index()` — map slugified directory name to directory, built once and cached
   - `digest_file(path) -> str` — sha256, cached by `(path, size, mtime_ns)`
   - `resolve(character, *, require_voice: bool) -> CharacterAssets` — raises
     `AssetResolutionError` when the directory is missing, when no image is present, or when a
     voice clip is required and absent
   - Files sorted by name; unknown extensions ignored

---

## Group 4: The Stage

7. `AssetManagerStage`:
   - `name = "assets"`, `state = StageState.BINDING_ASSETS`, `exclusive = False`,
     `retry_entry = False`
   - `async def run(ctx)` — resolves every character in `ctx.shot.characters`, requiring a voice
     clip only for those with dialogue in that shot; attaches `assets` and `asset_digests`
   - A shot with no characters resolves to nothing and succeeds

---

## Group 5: Fixture Tree and Tests

8. `tests/conftest.py` — an `asset_tree` fixture building a small tree under `tmp_path`:
   `characters/marlowe/{marlowe-01.png,marlowe-voice.wav}`,
   `characters/dr-evelyn-watts/{evelyn.jpg}` (image only, no voice),
   `characters/extra-no-assets/` (empty directory).

9. `tests/test_asset_library.py`:
   - slugify cases, including punctuation and case
   - a directory named `Marlowe` resolves for the character `"Marlowe"`
   - all images resolved and sorted; unknown extensions ignored
   - digests are sha256 of content, stable, and differ for different content
   - the digest cache does not re-read an unchanged file (patch `Path.read_bytes` and count)
   - a changed file produces a changed digest despite the cache
   - missing directory, missing image, and missing-but-required voice each raise with a remedy

10. `tests/test_asset_manager_stage.py`:
    - a shot with one speaking character gets image + voice digests attached
    - a silent character needs no voice clip (`dr-evelyn-watts` resolves fine when not speaking)
    - the same character speaking **does** require a voice clip and fails without one
    - a shot with no characters succeeds with nothing attached
    - a character with no assets raises `AssetResolutionError` naming them
    - **through the Phase 3 runner**: a shot with an unresolvable character ends `FAILED` while its
      siblings reach `ACCEPTED` — the policy chosen in Phase 3, proven end to end
    - digest keys are readable and include the filename
    - assets survive `begin_attempt` across a retry
