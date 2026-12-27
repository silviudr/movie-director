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
from movie_director.stages.screenplay import names_person

__all__ = [
    "AUDIO_SUFFIXES",
    "CHARACTERS_DIRNAME",
    "IMAGE_SUFFIXES",
    "SCENE_DIRNAME",
    "AssetLibrary",
    "AssetManagerStage",
    "AssetResolutionError",
]

CHARACTERS_DIRNAME = "characters"
SCENE_DIRNAME = "scene"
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

    def has_face(self, character: str) -> bool:
        """Whether `character` has at least one reference image."""
        directory = self._index().get(slugify(character))
        return directory is not None and bool(
            self._collect(directory, character, AssetKind.REFERENCE_IMAGE)
        )

    def cast(self) -> tuple[str, ...]:
        """Every character with a face, named after their directory ("tenant-one" -> "tenant one").

        Given to the Director so that it knows characters who appear without speaking. Found in
        Episode 2: the Director only knew a part's speakers, so Jonathan - silent in two parts but
        in nearly every shot - was never bound and would have been rendered as a stranger.
        Voice-only characters are left out: listed as visible, they would demand a face.
        """
        return tuple(
            directory.name.replace("-", " ").replace("_", " ")
            for directory in self._index().values()
            if self.has_face(directory.name)
        )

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

    def resolve(
        self, character: str, *, require_voice: bool, require_image: bool = True
    ) -> CharacterAssets:
        """Find everything for `character`, or explain what is missing and what to create.

        `require_image=False` is for a character who is only heard in a shot -- a voice-over has
        no face to keep consistent.
        """
        slug = slugify(character)
        directory = self._index().get(slug)
        if directory is None and not require_image and not require_voice:
            return CharacterAssets(character=character, slug=slug)
        if directory is None:
            raise AssetResolutionError(
                character,
                self.characters_dir,
                "no directory matched",
                f"create {self.characters_dir / slug}/ and put a reference image in it",
            )

        images = self._collect(directory, character, AssetKind.REFERENCE_IMAGE)
        if require_image and not images:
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

    def scene_references(self) -> tuple[ResolvedAsset, ...]:
        """Images of the setting and props, from `<asset_root>/scene/`, bound to every shot.

        Phase 11 real-script test: characters held their identity once referenced, but the office,
        cabinet and teacup were described only in text and drifted between shots.
        """
        directory = self.root / SCENE_DIRNAME
        if not directory.is_dir():
            return ()
        return tuple(
            ResolvedAsset(
                character="scene",
                kind=AssetKind.SCENE_REFERENCE,
                path=child,
                digest=self.digest_file(child),
            )
            for child in sorted(directory.iterdir())
            if child.is_file() and child.suffix.lower() in self.image_suffixes
        )


class AssetManagerStage:
    """Binds every character in a shot to their reference material."""

    name = "assets"
    state = StageState.BINDING_ASSETS
    exclusive = False
    retry_entry = False

    def __init__(self, library: AssetLibrary, *, require_voice_clips: bool = True) -> None:
        self.library = library
        self.require_voice_clips = require_voice_clips
        """When False, a speaker without a voice clip is rendered with a voice the model invents.
        Strict by default; relaxed explicitly when the material simply does not exist."""

    async def run(self, ctx: ShotContext) -> ShotContext:
        """Resolve each character, requiring a voice clip only from those who speak here."""
        speakers = {line.character for line in ctx.shot.dialogue}
        heard_only = speakers - {
            line.character for line in ctx.shot.dialogue if not line.voice_over
        }
        resolved: list[ResolvedAsset] = []
        for character in ctx.shot.characters:
            # Someone only heard needs no face, unless the picture names them.
            unseen = character in heard_only and not names_person(
                ctx.shot.visual_prompt, character, on_screen_text=ctx.shot.on_screen_text
            )
            found = self.library.resolve(
                character,
                require_voice=self.require_voice_clips and character in speakers,
                # Never demanded of someone only heard, even when the description names them.
                # Found in Episode 1: "Cael is not visible, but his presence is implied" named a
                # voice-only character, and the shot failed for want of a face he does not have.
                require_image=character not in heard_only,
            )
            # And gets none: a face sent to the video model is a face it puts in the frame. Found
            # in the Three Deaths run, where an insert shot of folders kept growing Jonathan.
            resolved.extend(
                a for a in found.all_assets if not (unseen and a.kind is AssetKind.REFERENCE_IMAGE)
            )
        # Character references first: the generator caps references at nine, and identity
        # matters more than set dressing.
        resolved.extend(self.library.scene_references())

        assets = tuple(resolved)
        return ctx.with_artifacts(
            assets=assets,
            asset_digests={asset.digest_key: asset.digest for asset in assets},
        )
