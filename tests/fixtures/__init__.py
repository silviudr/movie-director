"""Canned payloads, kept as files so they read like what a server actually sends."""

import json
from pathlib import Path
from typing import Any

FIXTURE_ROOT = Path(__file__).parent


def load_fixture(relative_path: str) -> dict[str, Any]:
    """Load a JSON fixture by path relative to `tests/fixtures/`."""
    payload: dict[str, Any] = json.loads((FIXTURE_ROOT / relative_path).read_text())
    return payload
