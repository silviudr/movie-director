"""Typed settings for the whole pipeline.

Loading is pure: it validates shapes, ranges, and required fields, and touches nothing outside the
process. Liveness belongs to `preflight`, so that constructing a settings object never needs a
network stub -- which is what keeps the suite runnable with no GPU and no connection.

Precedence, highest first: explicit arguments, environment, TOML file, defaults.
"""

from __future__ import annotations

import os
from contextvars import ContextVar
from pathlib import Path
from typing import Annotated

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from movie_director.config.errors import ConfigurationError
from movie_director.pipeline.retry import RetryPolicy
from movie_director.schemas.constants import (
    DEFAULT_SHOT_DURATION_SECONDS,
    MAX_SHOT_DURATION_SECONDS,
    MIN_SHOT_DURATION_SECONDS,
)

__all__ = [
    "CONFIG_ENV_VAR",
    "DEFAULT_CONFIG_FILENAME",
    "GeneratorSettings",
    "PathSettings",
    "PipelineSettings",
    "Settings",
    "VllmRoleSettings",
    "VllmSettings",
    "load_settings",
    "resolve_config_path",
]

CONFIG_ENV_VAR = "MOVIE_DIRECTOR_CONFIG"
DEFAULT_CONFIG_FILENAME = "movie-director.toml"

PositiveFloat = Annotated[float, Field(gt=0)]

_toml_path: ContextVar[Path | None] = ContextVar("_toml_path", default=None)
"""The TOML file `load_settings` resolved, read back by `settings_customise_sources`.

pydantic-settings builds its sources in a classmethod that receives no runtime arguments, so
the resolved path has to reach it out of band. A context var keeps that confined to this
module and safe under concurrency, which building a subclass per call was not.
"""


class VllmRoleSettings(BaseModel):
    """One vLLM-hosted role. Several roles may share a base URL."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_url: AnyHttpUrl = AnyHttpUrl("http://localhost:8000/v1")
    model_id: str = Field(min_length=1)
    api_key: SecretStr | None = None
    """Redacted in repr and in dumps: settings objects end up in logs and error messages."""

    timeout_seconds: PositiveFloat = 120.0

    request_options: dict[str, object] = Field(default_factory=dict)
    """Extra fields merged into every chat request for this role.

    Model-specific knobs live here rather than in code -- for example
    `{chat_template_kwargs = {enable_thinking = false}}` for a Qwen3 reasoning model, whose
    thinking would otherwise precede every structured reply.
    """


class VllmSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    director: VllmRoleSettings = VllmRoleSettings(model_id="Qwen/Qwen2.5-72B-Instruct")
    asset_manager: VllmRoleSettings = VllmRoleSettings(model_id="Qwen/Qwen2.5-7B-Instruct")
    evaluator: VllmRoleSettings = VllmRoleSettings(model_id="Qwen/Qwen2.5-VL-32B-Instruct")

    @property
    def roles(self) -> dict[str, VllmRoleSettings]:
        return {
            "director": self.director,
            "asset_manager": self.asset_manager,
            "evaluator": self.evaluator,
        }


class GeneratorSettings(BaseModel):
    """The out-of-process video model. Diffusion, so not served by vLLM -- see tech-stack ADR."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    script_path: Path = Path("scripts/generate_video.py")
    python_executable: Path = Path("python3")
    model_id: str = Field(default="MiniMax-H3", min_length=1)
    timeout_seconds: PositiveFloat = 1800.0


class PathSettings(BaseModel):
    """External binaries and the two roots the pipeline reads from and writes to.

    `asset_root` and `output_root` are roots and nothing more. What goes underneath them is still
    an open question -- see backlog/2026-09-20-asset-store-and-provenance.md.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    ffmpeg: Path = Path("ffmpeg")
    ffprobe: Path = Path("ffprobe")
    asset_root: Path = Path("assets")
    output_root: Path = Path("output")


class PipelineSettings(BaseModel):
    """Knobs that get tuned repeatedly once real renders start."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shot_duration_seconds: Annotated[
        float, Field(ge=MIN_SHOT_DURATION_SECONDS, le=MAX_SHOT_DURATION_SECONDS)
    ] = DEFAULT_SHOT_DURATION_SECONDS
    max_attempts: Annotated[int, Field(ge=1)] = 3
    max_concurrent_shots: Annotated[int, Field(ge=1)] = 2
    evaluation_threshold: Annotated[float, Field(ge=0.0, le=1.0)] = 0.7
    accept_best_floor: Annotated[float, Field(ge=0.0, le=1.0)] | None = None
    """Keep the best take when every attempt is rejected. See `RetryPolicy`."""
    evaluation_samples: Annotated[int, Field(ge=1)] = 1
    """Independent evaluator judgements per take; the median is used."""
    require_voice_clips: bool = True
    """Refuse to render a speaker without a voice clip. Set False to let the model invent voices."""
    style: str = ""
    """A fixed visual style for every shot, e.g. one per look of a multi-part film. Empty lets the
    Director choose."""

    def retry_policy(self) -> RetryPolicy:
        return RetryPolicy(max_attempts=self.max_attempts, accept_best_floor=self.accept_best_floor)


def resolve_config_path(explicit: Path | str | None = None) -> Path | None:
    """Find the TOML file, or return None if there legitimately is not one.

    A path that was *named* -- explicitly or via the environment -- but does not exist is an error.
    Falling back to defaults on a typo would produce a silently misconfigured run.
    """
    if explicit is not None:
        path = Path(explicit)
        if not path.is_file():
            msg = f"config file {str(path)!r} does not exist"
            raise ConfigurationError(msg)
        return path

    from_env = os.environ.get(CONFIG_ENV_VAR)
    if from_env:
        path = Path(from_env)
        if not path.is_file():
            msg = f"{CONFIG_ENV_VAR} points at {from_env!r}, which does not exist"
            raise ConfigurationError(msg)
        return path

    discovered = Path(DEFAULT_CONFIG_FILENAME)
    return discovered if discovered.is_file() else None


class Settings(BaseSettings):
    """The whole configuration, frozen for the life of a run."""

    model_config = SettingsConfigDict(
        frozen=True,
        extra="forbid",
        env_prefix="MOVIE_DIRECTOR_",
        env_nested_delimiter="__",
    )

    vllm: VllmSettings = VllmSettings()
    generator: GeneratorSettings = GeneratorSettings()
    paths: PathSettings = PathSettings()
    pipeline: PipelineSettings = PipelineSettings()

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Explicit arguments, then environment, then the TOML file, then defaults."""
        return (
            init_settings,
            env_settings,
            TomlConfigSettingsSource(settings_cls, toml_file=_toml_path.get()),
            file_secret_settings,
        )


def load_settings(config_path: Path | str | None = None, /, **overrides: object) -> Settings:
    """Build `Settings` from the resolved TOML file, the environment, and any overrides.

    `config_path` is positional-only so that a section named `config_path` could never collide
    with it in `**overrides`.
    """
    token = _toml_path.set(resolve_config_path(config_path))
    try:
        # Overrides arrive as raw values -- nested dicts, strings from a caller's own config --
        # and pydantic validates them into the section models. That is exactly what mypy objects
        # to here, so the ignore is the contract rather than a workaround.
        return Settings(**overrides)  # type: ignore[arg-type]
    finally:
        _toml_path.reset(token)
