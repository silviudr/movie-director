"""Settings: layering precedence, validation, and secret handling."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from movie_director.config import (
    CONFIG_ENV_VAR,
    DEFAULT_CONFIG_FILENAME,
    ConfigurationError,
    Settings,
    load_settings,
    resolve_config_path,
)
from movie_director.pipeline import RetryPolicy
from movie_director.schemas import DEFAULT_SHOT_DURATION_SECONDS

TOML = """
[pipeline]
shot_duration_seconds = 8.0
max_attempts = 5

[vllm.director]
model_id = "from-toml"
"""


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No inherited environment, and a working directory with no config to discover."""
    for key in list(__import__("os").environ):
        if key.startswith("MOVIE_DIRECTOR_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)


def _write(tmp_path: Path, body: str = TOML, name: str = "cfg.toml") -> Path:
    path = tmp_path / name
    path.write_text(body)
    return path


def test_defaults_construct_with_no_file_and_no_environment() -> None:
    settings = load_settings()
    assert settings.pipeline.max_attempts == 3
    assert settings.vllm.director.model_id


def test_shot_duration_defaults_to_the_phase_two_constant() -> None:
    """Config overrides the single source; it does not become a second one."""
    assert load_settings().pipeline.shot_duration_seconds == DEFAULT_SHOT_DURATION_SECONDS


def test_toml_overrides_defaults(tmp_path: Path) -> None:
    settings = load_settings(_write(tmp_path))
    assert settings.pipeline.shot_duration_seconds == 8.0
    assert settings.vllm.director.model_id == "from-toml"


def test_environment_overrides_toml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOVIE_DIRECTOR_PIPELINE__MAX_ATTEMPTS", "7")
    assert load_settings(_write(tmp_path)).pipeline.max_attempts == 7


def test_nested_field_is_settable_by_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MOVIE_DIRECTOR_VLLM__DIRECTOR__MODEL_ID", "from-env")
    assert load_settings(_write(tmp_path)).vllm.director.model_id == "from-env"


def test_explicit_overrides_beat_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MOVIE_DIRECTOR_PIPELINE__MAX_ATTEMPTS", "7")
    settings = load_settings(_write(tmp_path), pipeline={"max_attempts": 9})
    assert settings.pipeline.max_attempts == 9


def test_config_env_var_is_honoured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(CONFIG_ENV_VAR, str(_write(tmp_path)))
    assert load_settings().vllm.director.model_id == "from-toml"


def test_config_is_discovered_in_the_working_directory(tmp_path: Path) -> None:
    _write(tmp_path, name=DEFAULT_CONFIG_FILENAME)
    assert load_settings().vllm.director.model_id == "from-toml"


def test_no_config_anywhere_resolves_to_none() -> None:
    assert resolve_config_path() is None


def test_a_missing_explicit_path_raises_rather_than_falling_back() -> None:
    """A typo in a config path must not silently produce a defaults-only run."""
    with pytest.raises(ConfigurationError, match="does not exist"):
        load_settings("nope.toml")


def test_a_missing_env_named_path_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(CONFIG_ENV_VAR, "/nowhere/absent.toml")
    with pytest.raises(ConfigurationError, match=CONFIG_ENV_VAR):
        load_settings()


def test_unknown_toml_keys_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        load_settings(_write(tmp_path, "[pipeline]\nwarp_factor = 9\n"))


@pytest.mark.parametrize(
    "body",
    [
        "[pipeline]\nshot_duration_seconds = 0.1\n",
        "[pipeline]\nshot_duration_seconds = 600.0\n",
        "[pipeline]\nmax_attempts = 0\n",
        "[pipeline]\nmax_concurrent_shots = 0\n",
        "[pipeline]\nevaluation_threshold = 1.5\n",
        '[vllm.director]\nmodel_id = "m"\ntimeout_seconds = 0\n',
        '[generator]\nmodel_id = "m"\ntimeout_seconds = -1\n',
    ],
)
def test_out_of_range_values_are_rejected(tmp_path: Path, body: str) -> None:
    with pytest.raises(ValidationError):
        load_settings(_write(tmp_path, body))


def test_settings_are_frozen() -> None:
    settings = load_settings()
    with pytest.raises(ValidationError):
        settings.pipeline = settings.pipeline


def test_api_key_is_redacted_in_repr_and_dumps() -> None:
    settings = load_settings(vllm={"director": {"model_id": "m", "api_key": "hunter2"}})
    assert "hunter2" not in repr(settings)
    assert "hunter2" not in settings.model_dump_json()
    assert settings.vllm.director.api_key is not None
    assert settings.vllm.director.api_key.get_secret_value() == "hunter2"


def test_retry_policy_carries_the_configured_attempts() -> None:
    policy = load_settings(pipeline={"max_attempts": 5}).pipeline.retry_policy()
    assert isinstance(policy, RetryPolicy)
    assert policy.max_attempts == 5


def test_roles_expose_every_vllm_endpoint() -> None:
    assert set(load_settings().vllm.roles) == {"director", "asset_manager", "evaluator"}


def test_settings_type_is_preserved_through_loading() -> None:
    assert isinstance(load_settings(), Settings)
