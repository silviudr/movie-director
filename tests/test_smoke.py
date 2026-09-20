"""Smoke test: the package installs, imports, and single-sources its version."""

from importlib.metadata import version

import movie_director


def test_version_matches_distribution_metadata() -> None:
    assert version("movie-director") == movie_director.__version__
