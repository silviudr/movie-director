"""Live-hardware tests. Opt-in twice over: deselected by the `gpu` marker, and skipped unless
`MOVIE_DIRECTOR_GPU_CONFIG` names a config pointing at running services."""

import os
from pathlib import Path

import pytest

from movie_director.config import Settings, load_settings

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def gpu_settings() -> Settings:
    config = os.environ.get("MOVIE_DIRECTOR_GPU_CONFIG")
    if not config:
        pytest.skip("MOVIE_DIRECTOR_GPU_CONFIG is not set; live-hardware tests skipped")
    return load_settings(config)


@pytest.fixture(scope="session")
def sample_script() -> str:
    return (REPO / "deploy" / "sample-script.txt").read_text()
