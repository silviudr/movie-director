"""Binding characters to the reference material that keeps them consistent across shots.

Input layout only: `<asset_root>/characters/<slug>/` holding images and voice clips. How *output*
-- runs, takes, seeds, scores -- is laid out remains an open question; see
`backlog/2026-09-20-asset-store-and-provenance.md`. Nothing here creates or implies that structure.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from movie_director.pipeline.context import ShotContext
from movie_director.pipeline.state import StageState
from movie_director.schemas.assets import AssetKind, CharacterAssets, ResolvedAsset, slugify
from movie_director.stages.errors import StageError

__all__ = [
    "AUDIO_SUFFIXES",
    "CHARACTERS_DIRNAME",
    "IMAGE_SUFFIXES",
    "AssetLibrary",
    "AssetManagerStage",
    "AssetResolutionError",
]

CHARACTERS_DIRNAME = "characters"
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})
AUDIO_SUFFIXES = frozenset({".wav", ".mp3", ".flac", ".m4a", ".ogg"})


class AssetResolutionError(StageError):
    """A character in the shot has no usable reference material."""

    def __init__(self, character: str, searched: Path, detail: str, remedy: str) -> None:
        self.character = character
        self.searched = searched
        self.remedy = remedy
        super().__init__(
            f"no usable assets for character {character!r}: {detail} "
            f"(looked in {searched}). Fix: {remedy}"
        )


class AssetLibrary:
    """Resolves character names to files on disk, hashing what it binds."""

    def __init__(
        self,
        root: Path,
        *,
        image_suffixes: frozenset[str] = IMAGE_SUFFIXES,
        audio_suffixes: frozenset[str] = AUDIO_SUFFIXES,
    ) -> None:
        self.root = root
        self.characters_dir = root / CHARACTERS_DIRNAME
        self.image_suffixes = image_suffixes
        self.audio_suffixes = audio_suffixes
        self._dir_index: dict[str, Path] | None = None
        # Keyed by path, size and mtime: a twelve-shot scene may name one character ten times, and
        # re-reading a reference image per mention is pure waste.
        self._digests: dict[tuple[Path, int, int], str] = {}

    def _index(self) -> dict[str, Path]:
        """Slugified directory name to directory, built once."""
        if self._dir_index is None:
            if not self.characters_dir.is_dir():
                self._dir_index = {}
            else:
                self._dir_index = {
                    slugify(child.name): child
                    for child in sorted(self.characters_dir.iterdir())
                    if child.is_dir()
                }
        return self._dir_index

    def digest_file(self, path: Path) -> str:
        """sha256 of the file's content.

        Content rather than size and mtime alone: Principle 4 asks whether a rerun used the *same
        file*, not one that looks similar.
        """
        stat = path.stat()
        key = (path, stat.st_size, stat.st_mtime_ns)
        cached = self._digests.get(key)
        if cached is not None:
            return cached
        digest = f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"
        self._digests[key] = digest
        return digest

    def _collect(
        self, directory: Path, character: str, kind: AssetKind
    ) -> tuple[ResolvedAsset, ...]:
        suffixes = self.image_suffixes if kind is AssetKind.REFERENCE_IMAGE else self.audio_suffixes
        return tuple(
            ResolvedAsset(
                character=character, kind=kind, path=child, digest=self.digest_file(child)
            )
            for child in sorted(directory.iterdir())
            if child.is_file() and child.suffix.lower() in suffixes
        )

    def resolve(self, character: str, *, require_voice: bool) -> CharacterAssets:
        """Find everything for `character`, or explain what is missing and what to create."""
        slug = slugify(character)
        directory = self._index().get(slug)
        if directory is None:
            raise AssetResolutionError(
                character,
                self.characters_dir,
                "no directory matched",
                f"create {self.characters_dir / slug}/ and put a reference image in it",
            )

        images = self._collect(directory, character, AssetKind.REFERENCE_IMAGE)
        if not images:
            raise AssetResolutionError(
                character,
                directory,
                "the directory contains no reference image",
                f"add an image ({', '.join(sorted(self.image_suffixes))}) to {directory}",
            )

        voices = self._collect(directory, character, AssetKind.VOICE_CLIP)
        if require_voice and not voices:
            raise AssetResolutionError(
                character,
                directory,
                "the character speaks in this shot but has no voice clip",
                f"add a short voice recording ({', '.join(sorted(self.audio_suffixes))}) "
                f"to {directory}",
            )

        return CharacterAssets(character=character, slug=slug, images=images, voices=voices)


class AssetManagerStage:
    """Binds every character in a shot to their reference material."""

    name = "assets"
    state = StageState.BINDING_ASSETS
    exclusive = False
    retry_entry = False

    def __init__(self, library: AssetLibrary) -> None:
        self.library = library

    async def run(self, ctx: ShotContext) -> ShotContext:
        """Resolve each character, requiring a voice clip only from those who speak here."""
        speakers = {line.character for line in ctx.shot.dialogue}
        resolved: list[ResolvedAsset] = []
        for character in ctx.shot.characters:
            found = self.library.resolve(character, require_voice=character in speakers)
            resolved.extend(found.all_assets)

        assets = tuple(resolved)
        return ctx.with_artifacts(
            assets=assets,
            asset_digests={asset.digest_key: asset.digest for asset in assets},
        )
