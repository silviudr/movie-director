"""Preflight: local checks, stubbed endpoint probes, and actionable remedies.

No test here performs real network or subprocess I/O.
"""

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from movie_director.config import (
    ConfigurationError,
    PreflightIssue,
    Settings,
    assert_ready,
    check_endpoints,
    check_local,
    load_settings,
    preflight,
)


def _healthy(tmp_path: Path, **overrides: object) -> Settings:
    """A settings object whose local resources all exist, inside tmp_path."""
    script = tmp_path / "generate.py"
    script.write_text("# stub\n")
    assets = tmp_path / "assets"
    assets.mkdir()
    ffmpeg = tmp_path / "ffmpeg"
    ffmpeg.write_text("#!/bin/sh\n")
    ffprobe = tmp_path / "ffprobe"
    ffprobe.write_text("#!/bin/sh\n")
    base: dict[str, object] = {
        "generator": {"script_path": str(script)},
        "paths": {
            "asset_root": str(assets),
            "ffmpeg": str(ffmpeg),
            "ffprobe": str(ffprobe),
        },
    }
    base.update(overrides)
    return load_settings(**base)


def _components(issues: list[PreflightIssue]) -> set[str]:
    return {issue.component for issue in issues}


def test_a_healthy_configuration_reports_nothing(tmp_path: Path) -> None:
    assert check_local(_healthy(tmp_path)) == []


def test_missing_binaries_are_each_reported(tmp_path: Path) -> None:
    settings = _healthy(
        tmp_path,
        paths={
            "asset_root": str(tmp_path / "assets"),
            "ffmpeg": str(tmp_path / "absent-ffmpeg"),
            "ffprobe": str(tmp_path / "absent-ffprobe"),
        },
    )
    assert _components(check_local(settings)) == {"paths.ffmpeg", "paths.ffprobe"}


def test_missing_generator_script_is_reported(tmp_path: Path) -> None:
    settings = _healthy(tmp_path, generator={"script_path": str(tmp_path / "absent.py")})
    assert "generator.script_path" in _components(check_local(settings))


def test_missing_asset_root_is_reported(tmp_path: Path) -> None:
    script = tmp_path / "generate.py"
    script.write_text("#\n")
    settings = load_settings(
        generator={"script_path": str(script)},
        paths={"asset_root": str(tmp_path / "absent"), "ffmpeg": "sh", "ffprobe": "sh"},
    )
    assert "paths.asset_root" in _components(check_local(settings))


def test_a_bare_binary_name_is_looked_up_on_path(tmp_path: Path) -> None:
    """`ffmpeg` with no directory means 'find it on PATH', not 'a file in the cwd'."""
    script = tmp_path / "generate.py"
    script.write_text("#\n")
    assets = tmp_path / "assets"
    assets.mkdir()
    settings = load_settings(
        generator={"script_path": str(script)},
        paths={"asset_root": str(assets), "ffmpeg": "sh", "ffprobe": "sh"},
    )
    assert check_local(settings) == []


def test_every_issue_carries_a_remedy(tmp_path: Path) -> None:
    settings = load_settings(
        paths={"ffmpeg": str(tmp_path / "no"), "ffprobe": str(tmp_path / "no")}
    )
    issues = check_local(settings)
    assert issues
    for issue in issues:
        assert issue.remedy.strip()
        assert issue.component in str(issue)
        assert "Fix:" in str(issue)


def _stub_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_reachable_endpoints_report_nothing(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": []})

    async with _stub_client(handler) as client:
        assert await check_endpoints(_healthy(tmp_path), client=client) == []


@pytest.mark.asyncio
async def test_an_unreachable_endpoint_is_reported(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async with _stub_client(handler) as client:
        issues = await check_endpoints(_healthy(tmp_path), client=client)
    assert len(issues) == 1
    assert "director" in issues[0].component
    assert issues[0].remedy


@pytest.mark.asyncio
async def test_shared_base_urls_are_probed_once(tmp_path: Path) -> None:
    """All three roles normally share one server; probing it three times is waste."""
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json={"data": []})

    async with _stub_client(handler) as client:
        await check_endpoints(_healthy(tmp_path), client=client)
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_distinct_base_urls_are_each_probed(tmp_path: Path) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json={"data": []})

    settings = _healthy(
        tmp_path,
        vllm={
            "director": {"model_id": "a", "base_url": "http://localhost:8000/v1"},
            "asset_manager": {"model_id": "b", "base_url": "http://localhost:8001/v1"},
            "evaluator": {"model_id": "c", "base_url": "http://localhost:8000/v1"},
        },
    )
    async with _stub_client(handler) as client:
        await check_endpoints(settings, client=client)
    assert len(seen) == 2


@pytest.mark.asyncio
async def test_preflight_can_skip_endpoint_probing(tmp_path: Path) -> None:
    """Phases 1-10 must be able to validate a config without a network."""
    assert await preflight(_healthy(tmp_path), include_endpoints=False) == []


def test_assert_ready_is_a_noop_when_clean() -> None:
    assert_ready([])


def test_assert_ready_lists_every_failing_component() -> None:
    issues = [
        PreflightIssue(component="paths.ffmpeg", detail="missing", remedy="install ffmpeg"),
        PreflightIssue(component="vllm (director)", detail="no answer", remedy="start vLLM"),
    ]
    with pytest.raises(ConfigurationError) as excinfo:
        assert_ready(issues)
    message = str(excinfo.value)
    assert "2 issue(s)" in message
    assert "paths.ffmpeg" in message
    assert "vllm (director)" in message
    assert "install ffmpeg" in message
