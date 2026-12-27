"""Resolution, hashing, and the failure messages."""

from pathlib import Path

import pytest

from movie_director.schemas import AssetKind, slugify
from movie_director.stages import AssetLibrary, AssetResolutionError


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Marlowe", "marlowe"),
        ("  MARLOWE  ", "marlowe"),
        ("Dr. Evelyn Watts", "dr-evelyn-watts"),
        ("O'Brien", "o-brien"),
        ("Jean-Luc", "jean-luc"),
    ],
)
def test_slugify(name: str, expected: str) -> None:
    assert slugify(name) == expected


def test_a_differently_cased_directory_still_resolves(asset_tree: Path) -> None:
    """`Dr. Evelyn Watts/` on disk must match the character name from the script."""
    found = AssetLibrary(asset_tree).resolve("Dr. Evelyn Watts", require_voice=False)
    assert found.slug == "dr-evelyn-watts"
    assert len(found.images) == 1


def test_all_images_resolve_sorted_and_non_assets_are_ignored(asset_tree: Path) -> None:
    found = AssetLibrary(asset_tree).resolve("Marlowe", require_voice=False)
    assert [a.path.name for a in found.images] == ["marlowe-01.png", "marlowe-02.png"]
    assert [a.path.name for a in found.voices] == ["marlowe-voice.wav"]
    assert all(a.path.suffix != ".txt" for a in found.all_assets)


def test_kinds_are_assigned_correctly(asset_tree: Path) -> None:
    found = AssetLibrary(asset_tree).resolve("Marlowe", require_voice=True)
    assert {a.kind for a in found.images} == {AssetKind.REFERENCE_IMAGE}
    assert {a.kind for a in found.voices} == {AssetKind.VOICE_CLIP}


def test_digest_is_sha256_of_content(asset_tree: Path) -> None:
    import hashlib

    library = AssetLibrary(asset_tree)
    path = asset_tree / "characters" / "marlowe" / "marlowe-01.png"
    expected = f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"
    assert library.digest_file(path) == expected


def test_different_content_gives_a_different_digest(asset_tree: Path) -> None:
    library = AssetLibrary(asset_tree)
    marlowe = asset_tree / "characters" / "marlowe"
    assert library.digest_file(marlowe / "marlowe-01.png") != library.digest_file(
        marlowe / "marlowe-02.png"
    )


def test_the_cache_avoids_re_reading_an_unchanged_file(
    asset_tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = AssetLibrary(asset_tree)
    path = asset_tree / "characters" / "marlowe" / "marlowe-01.png"
    first = library.digest_file(path)

    reads: list[int] = []
    original = Path.read_bytes

    def counting(self: Path) -> bytes:
        reads.append(1)
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", counting)
    assert library.digest_file(path) == first
    assert reads == [], "an unchanged file was re-read despite the cache"


def test_a_changed_file_is_hashed_again(asset_tree: Path) -> None:
    library = AssetLibrary(asset_tree)
    path = asset_tree / "characters" / "marlowe" / "marlowe-01.png"
    before = library.digest_file(path)
    path.write_bytes(b"\x89PNG entirely different content here")
    assert library.digest_file(path) != before


def test_missing_character_directory_explains_what_to_create(asset_tree: Path) -> None:
    with pytest.raises(AssetResolutionError) as excinfo:
        AssetLibrary(asset_tree).resolve("Nobody", require_voice=False)
    message = str(excinfo.value)
    assert "Nobody" in message
    assert "nobody" in message, "the remedy should name the directory to create"
    assert "Fix:" in message


def test_a_directory_with_no_image_is_an_error(asset_tree: Path) -> None:
    with pytest.raises(AssetResolutionError, match="no reference image"):
        AssetLibrary(asset_tree).resolve("extra-no-assets", require_voice=False)


def test_a_missing_required_voice_clip_is_an_error(asset_tree: Path) -> None:
    with pytest.raises(AssetResolutionError, match="speaks in this shot"):
        AssetLibrary(asset_tree).resolve("Dr. Evelyn Watts", require_voice=True)


def test_a_missing_voice_clip_is_fine_when_not_required(asset_tree: Path) -> None:
    found = AssetLibrary(asset_tree).resolve("Dr. Evelyn Watts", require_voice=False)
    assert found.voices == ()


def test_an_absent_asset_root_fails_clearly(tmp_path: Path) -> None:
    with pytest.raises(AssetResolutionError, match="no directory matched"):
        AssetLibrary(tmp_path / "nowhere").resolve("Marlowe", require_voice=False)


def test_the_cast_is_everyone_with_a_face(asset_tree: Path) -> None:
    """Voice-only characters are not in it: listed as visible, they would demand a face."""
    voice_only = asset_tree / "characters" / "cael"
    voice_only.mkdir()
    (voice_only / "cael-voice.wav").write_bytes(b"RIFF cael")
    library = AssetLibrary(asset_tree)
    assert set(library.cast()) == {"Dr. Evelyn Watts", "marlowe"}
    assert library.has_face("MARLOWE")
    assert not library.has_face("Cael")
    assert not library.has_face("nobody")
