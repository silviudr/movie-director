"""Shared fixtures."""

from pathlib import Path

import pytest


@pytest.fixture
def asset_tree(tmp_path: Path) -> Path:
    """A small character asset tree.

    - marlowe:          one image, one voice clip
    - dr-evelyn-watts:  image only, no voice clip
    - extra-no-assets:  an empty directory
    """
    characters = tmp_path / "characters"

    marlowe = characters / "marlowe"
    marlowe.mkdir(parents=True)
    (marlowe / "marlowe-01.png").write_bytes(b"\x89PNG marlowe one")
    (marlowe / "marlowe-02.png").write_bytes(b"\x89PNG marlowe two")
    (marlowe / "marlowe-voice.wav").write_bytes(b"RIFF marlowe voice")
    (marlowe / "notes.txt").write_text("not an asset")

    evelyn = characters / "Dr. Evelyn Watts"
    evelyn.mkdir(parents=True)
    (evelyn / "evelyn.jpg").write_bytes(b"\xff\xd8 evelyn")

    (characters / "extra-no-assets").mkdir(parents=True)

    return tmp_path
