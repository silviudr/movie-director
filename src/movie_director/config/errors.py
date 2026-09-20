"""Configuration faults."""

from __future__ import annotations

from movie_director.pipeline.errors import PipelineError

__all__ = ["ConfigurationError"]


class ConfigurationError(PipelineError):
    """The configuration is unusable: missing, malformed, or pointing at something absent."""
