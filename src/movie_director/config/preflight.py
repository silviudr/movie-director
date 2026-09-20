"""Liveness checks, run on demand rather than at load.

Loading `Settings` stays pure so that constructing a config object never needs a network stub.
Everything that talks to the outside world lives here, behind an explicit call the test suite does
not make.

Checks report rather than raise: a run that is missing ffmpeg *and* pointing at a dead endpoint
should say so once, not across three restarts.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

import httpx

from movie_director.config.errors import ConfigurationError
from movie_director.config.settings import Settings

__all__ = [
    "PreflightIssue",
    "assert_ready",
    "check_endpoints",
    "check_local",
    "preflight",
]


@dataclass(frozen=True, slots=True)
class PreflightIssue:
    """Something that will break a run, and what to do about it."""

    component: str
    detail: str
    remedy: str

    def __str__(self) -> str:
        return f"[{self.component}] {self.detail}. Fix: {self.remedy}"


def _resolve_binary(candidate: Path) -> bool:
    """True if the binary exists, whether named bare (found on PATH) or given as a path."""
    if candidate.is_absolute() or candidate.parent != Path():
        return candidate.is_file()
    return shutil.which(str(candidate)) is not None


def check_local(settings: Settings) -> list[PreflightIssue]:
    """Everything checkable without leaving the machine."""
    issues: list[PreflightIssue] = []

    for label, binary in (("ffmpeg", settings.paths.ffmpeg), ("ffprobe", settings.paths.ffprobe)):
        if not _resolve_binary(binary):
            issues.append(
                PreflightIssue(
                    component=f"paths.{label}",
                    detail=f"{str(binary)!r} was not found on PATH or at that location",
                    remedy=f"install ffmpeg, or set paths.{label} to its full path",
                )
            )

    script = settings.generator.script_path
    if not script.is_file():
        issues.append(
            PreflightIssue(
                component="generator.script_path",
                detail=f"the generator inference script {str(script)!r} does not exist",
                remedy="point generator.script_path at the video model's inference script",
            )
        )

    if not settings.paths.asset_root.is_dir():
        issues.append(
            PreflightIssue(
                component="paths.asset_root",
                detail=f"{str(settings.paths.asset_root)!r} is not a directory",
                remedy="create the directory, or set paths.asset_root to where references live",
            )
        )

    return issues


async def check_endpoints(
    settings: Settings, *, client: httpx.AsyncClient | None = None
) -> list[PreflightIssue]:
    """Ask each distinct vLLM base URL for its model list.

    Distinct URLs are probed once even when all three roles share one server, which is the normal
    single-box arrangement.
    """
    by_url: dict[str, list[str]] = {}
    for role, config in settings.vllm.roles.items():
        by_url.setdefault(str(config.base_url).rstrip("/"), []).append(role)

    owns_client = client is None
    client = client or httpx.AsyncClient(timeout=5.0)
    issues: list[PreflightIssue] = []
    try:
        for url, roles in by_url.items():
            try:
                response = await client.get(f"{url}/models")
                response.raise_for_status()
            # Deliberately total: any failure to reach the endpoint is a reportable issue,
            # not something to propagate out of a diagnostic routine.
            except Exception as exc:
                issues.append(
                    PreflightIssue(
                        component=f"vllm ({', '.join(sorted(roles))})",
                        detail=f"{url} did not answer: {type(exc).__name__}: {exc}",
                        remedy=f"start vLLM at {url}, or point those roles at a running server",
                    )
                )
    finally:
        if owns_client:
            await client.aclose()
    return issues


async def preflight(
    settings: Settings,
    *,
    include_endpoints: bool = True,
    client: httpx.AsyncClient | None = None,
) -> list[PreflightIssue]:
    """Every check, local first."""
    issues = check_local(settings)
    if include_endpoints:
        issues.extend(await check_endpoints(settings, client=client))
    return issues


def assert_ready(issues: list[PreflightIssue]) -> None:
    """Raise if anything is wrong, listing every problem and its remedy."""
    if not issues:
        return
    body = "\n".join(f"  - {issue}" for issue in issues)
    msg = f"configuration is not ready ({len(issues)} issue(s)):\n{body}"
    raise ConfigurationError(msg)
