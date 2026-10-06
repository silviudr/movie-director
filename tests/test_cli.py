"""The command line. `main` takes argv, so nothing here touches sys.argv."""

import sys
from pathlib import Path

import httpx
import pytest

from movie_director.adapters import HttpRetrySettings, VllmClient
from movie_director.cli import build_parser, main
from movie_director.config import VllmRoleSettings
from tests.fixtures import load_fixture

FIXTURES = Path(__file__).parent / "fixtures"
NO_WAIT = HttpRetrySettings(max_attempts=1, initial_backoff_seconds=0.0)


def _stub_client(fixture: str) -> VllmClient:
    """A client answering every request with one canned fixture."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=load_fixture(f"vllm/{fixture}.json"))

    return VllmClient(
        "r",
        VllmRoleSettings(model_id="m"),
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        retry=NO_WAIT,
    )


def _config(asset_tree: Path, tmp_path: Path) -> Path:
    """A TOML config wiring every external tool to a stand-in."""
    path = tmp_path / "movie-director.toml"
    path.write_text(
        f"""
[paths]
asset_root = {str(asset_tree)!r}
ffmpeg = {str(FIXTURES / "fake_ffmpeg.py")!r}
ffprobe = {str(FIXTURES / "fake_ffprobe.py")!r}
output_root = {str(tmp_path / "out")!r}

[generator]
script_path = {str(FIXTURES / "fake_inference.py")!r}
python_executable = {sys.executable!r}
model_id = "fake-video-model"
"""
    )
    return path


def test_help_works_for_every_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    for argv in (["--help"], ["run", "--help"], ["inspect", "--help"], ["preflight", "--help"]):
        with pytest.raises(SystemExit) as excinfo:
            main(argv)
        assert excinfo.value.code == 0
        capsys.readouterr()


def test_version_is_reported() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0


def test_a_missing_script_file_is_a_clear_error_not_a_traceback(
    asset_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "--config",
            str(_config(asset_tree, tmp_path)),
            "run",
            "--script",
            str(tmp_path / "no.txt"),
        ]
    )
    assert code == 2
    assert "does not exist" in capsys.readouterr().err


def test_a_missing_config_file_is_a_clear_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--config", str(tmp_path / "absent.toml"), "inspect", "--run-id", "x"])
    assert code == 2
    assert "configuration error" in capsys.readouterr().err


def test_inspect_on_an_unknown_run_is_a_clear_error(
    asset_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--config", str(_config(asset_tree, tmp_path)), "inspect", "--run-id", "nope"])
    assert code == 2
    assert "no run directory" in capsys.readouterr().err


def test_preflight_reports_issues_with_remedies(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "cfg.toml"
    config.write_text(
        "[paths]\nffmpeg = '/nowhere/ffmpeg'\nffprobe = '/nowhere/ffprobe'\n"
        "asset_root = '/nowhere/assets'\n\n"
        "[generator]\nscript_path = '/nowhere/generate.py'\nmodel_id = 'm'\n\n"
        "[vllm.director]\nmodel_id = 'm'\nbase_url = 'http://127.0.0.1:1/v1'\n"
        "[vllm.asset_manager]\nmodel_id = 'm'\nbase_url = 'http://127.0.0.1:1/v1'\n"
        "[vllm.evaluator]\nmodel_id = 'm'\nbase_url = 'http://127.0.0.1:1/v1'\n"
    )
    code = main(["--config", str(config), "preflight"])
    err = capsys.readouterr().err
    assert code == 1
    assert "paths.ffmpeg" in err
    assert "Fix:" in err


# Not an async test: `main` owns the event loop via asyncio.run().
def test_run_then_inspect(
    asset_tree: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The documented walkthrough, end to end through the CLI."""

    def fake_client(role: str, settings: object, **kwargs: object) -> VllmClient:
        fixture = "director_valid" if role == "director" else "eval_pass"
        return _stub_client(fixture)

    monkeypatch.setattr("movie_director.composition.VllmClient", fake_client)

    config = _config(asset_tree, tmp_path)
    script = tmp_path / "script.txt"
    script.write_text("INT. LOBBY - NIGHT\nMarlowe steps in from the rain.")

    code = main(["--config", str(config), "run", "--script", str(script), "--run-id", "cli-run"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "run cli-run" in out
    assert "reel:" in out
    assert (tmp_path / "out" / "runs" / "cli-run" / "reel.mp4").is_file()

    assert main(["--config", str(config), "inspect", "--run-id", "cli-run"]) == 0
    inspected = capsys.readouterr().out
    assert "run cli-run" in inspected
    assert "accepted" in inspected
    assert "reel:" in inspected


def test_the_parser_requires_a_subcommand() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args([])


def test_plan_prints_the_breakdown_without_rendering(
    asset_tree: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_client(role: str, settings: object, **kwargs: object) -> VllmClient:
        return _stub_client("director_valid")

    monkeypatch.setattr("movie_director.composition.VllmClient", fake_client)
    script = tmp_path / "script.txt"
    script.write_text("INT. LOBBY - NIGHT\\nMarlowe steps in from the rain.")
    saved = tmp_path / "plan.json"

    code = main(
        [
            "--config",
            str(_config(asset_tree, tmp_path)),
            "plan",
            "--script",
            str(script),
            "--json",
            str(saved),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "Cold Open: 2 shots" in out
    assert "Marlowe: You never called me back." in out
    assert saved.is_file()
    assert not (tmp_path / "out" / "runs").exists(), "plan must not render anything"


def test_a_saved_plan_is_filmed_without_calling_the_director(
    asset_tree: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`plan --json` then `run --plan`: the reviewed breakdown is the one rendered."""
    roles: list[str] = []

    def fake_client(role: str, settings: object, **kwargs: object) -> VllmClient:
        roles.append(role)
        return _stub_client("director_valid" if role == "director" else "eval_pass")

    monkeypatch.setattr("movie_director.composition.VllmClient", fake_client)
    config = str(_config(asset_tree, tmp_path))
    script = tmp_path / "script.txt"
    script.write_text("INT. LOBBY - NIGHT\nMarlowe steps in from the rain.")
    saved = tmp_path / "plan.json"
    assert main(["--config", config, "plan", "--script", str(script), "--json", str(saved)]) == 0
    roles.clear()

    code = main(["--config", config, "run", "--plan", str(saved), "--run-id", "from-plan"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "director" not in roles
    shots = tmp_path / "out" / "runs" / "from-plan" / "shots"
    assert sorted(p.name for p in shots.iterdir()) == ["from-plan-shot-000", "from-plan-shot-001"]


def test_run_takes_a_script_or_a_plan_not_both(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["run", "--script", "a.txt", "--plan", "b.json"])
    with pytest.raises(SystemExit):
        build_parser().parse_args(["run"])


def test_a_file_that_is_not_a_plan_is_a_clear_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bogus = tmp_path / "plan.json"
    bogus.write_text('{"title": "no shots here"}')
    config = tmp_path / "movie-director.toml"
    config.write_text("")
    assert main(["--config", str(config), "run", "--plan", str(bogus)]) == 2
    assert "is not a saved plan" in capsys.readouterr().err
