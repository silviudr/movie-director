"""Reference material bound to a shot: what it is, where it came from, and its digest.

These live in `schemas` rather than `stages` because `ShotContext` has to carry them -- the
generator needs actual files, not just hashes -- and `pipeline` must never import `stages`.
"""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["AssetKind", "CharacterAssets", "ResolvedAsset", "slugify"]

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slugify(name: str) -> str:
    """Reduce a character name to a directory-safe slug.

    Applied to both the name from the script and the directory names on disk, so `Marlowe/`,
    `marlowe/` and `MARLOWE/` all match the character "Marlowe".
    """
    return _NON_ALNUM.sub("-", name.strip().casefold()).strip("-")


class AssetKind(StrEnum):
    """What a bound file is for."""

    REFERENCE_IMAGE = "reference_image"
    VOICE_CLIP = "voice_clip"
    SCENE_REFERENCE = "scene_reference"
    """The setting and its props -- the same for every shot of a scene, bound to all of them."""


class ResolvedAsset(BaseModel):
    """One file bound to one character, with the digest that proves which file it was."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    character: Annotated[str, Field(min_length=1)]
    kind: AssetKind
    path: Path
    digest: Annotated[str, Field(min_length=1)]

    @property
    def digest_key(self) -> str:
        """The key this asset occupies in `Take.asset_digests`.

        Readable on purpose: these end up in provenance records that a person reads when a
        character has drifted and they are working out which reference was actually used.
        """
        return f"{self.kind}:{slugify(self.character)}:{self.path.name}"


class CharacterAssets(BaseModel):
    """Everything resolved for one character."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    character: Annotated[str, Field(min_length=1)]
    slug: Annotated[str, Field(min_length=1)]
    images: tuple[ResolvedAsset, ...] = ()
    voices: tuple[ResolvedAsset, ...] = ()

    @property
    def all_assets(self) -> tuple[ResolvedAsset, ...]:
        return (*self.images, *self.voices)
