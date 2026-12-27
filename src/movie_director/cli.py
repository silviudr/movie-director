"""The command line.

Thin by design: every subcommand resolves settings, calls one function in `composition`, and
prints. Expected problems -- a missing script, an unreachable endpoint, every shot failing -- print
a message and return a non-zero code rather than a traceback.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from movie_director import __version__
from movie_director.composition import (
    faceless_on_screen,
    plan_script,
    run_script,
    summarise_run,
)
from movie_director.config.errors import ConfigurationError
from movie_director.config.preflight import assert_ready, preflight
from movie_director.config.settings import Settings, load_settings
from movie_director.pipeline.errors import PipelineError
from movie_director.schemas.scene import Scene
from movie_director.stages.assets import AssetLibrary
from movie_director.storage import RunLayout

__all__ = ["build_parser", "main"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="movie-director",
        description="Local-first autonomous video generation pipeline.",
    )
    parser.add_argument("--version", action="version", version=f"movie-director {__version__}")
    parser.add_argument("--config", type=Path, default=None, help="path to a TOML config file")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="break a script into shots, render, and assemble a reel")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--script", type=Path, help="the script file to film")
    source.add_argument(
        "--plan",
        type=Path,
        help="a breakdown saved by `plan --json`: film exactly those shots, skip the Director",
    )
    run.add_argument("--run-id", default=None, help="reuse or name a run directory")
    run.add_argument(
        "--resume",
        action="store_true",
        help="skip shots whose take was already accepted in this run directory",
    )
    run.add_argument("--seed", type=int, default=0, help="base seed for the first attempt")

    inspect = sub.add_parser("inspect", help="report what is on disk for a run")
    inspect.add_argument("--run-id", required=True)

    sub.add_parser("preflight", help="check binaries, scripts and endpoints before a run")

    plan = sub.add_parser(
        "plan", help="show the Director's shot breakdown for a script, without rendering"
    )
    plan.add_argument("--script", type=Path, required=True, help="the script file to plan")
    plan.add_argument("--json", type=Path, default=None, help="also save the breakdown as JSON")
    return parser


def _settings(args: argparse.Namespace) -> Settings:
    return load_settings(args.config)


def _cmd_run(args: argparse.Namespace) -> int:
    settings = _settings(args)
    source: Path = args.plan or args.script
    kind = "plan" if args.plan else "script"
    if not source.is_file():
        print(f"error: {kind} file {str(source)!r} does not exist", file=sys.stderr)
        return 2

    plan: Scene | None = None
    if args.plan is not None:
        try:
            plan = Scene.model_validate_json(args.plan.read_text())
        except ValidationError as exc:
            print(f"error: {str(args.plan)!r} is not a saved plan: {exc}", file=sys.stderr)
            return 2

    summary = asyncio.run(
        run_script(
            settings,
            plan.source_text if plan is not None else args.script.read_text(),
            run_id=args.run_id,
            resume=args.resume,
            base_seed=args.seed,
            plan=plan,
        )
    )

    print(f"run {summary.run_id}: {summary.scene_title}")
    print(f"  shots: {summary.total_shots}")
    if summary.resumed:
        print(f"  resumed: {len(summary.resumed)} ({', '.join(summary.resumed)})")
    print(f"  accepted: {len(summary.accepted)}")
    if summary.failed:
        print(f"  failed: {len(summary.failed)} ({', '.join(summary.failed)})")
    if summary.reel_path is not None:
        print(f"  reel: {summary.reel_path}")
    else:
        print("  reel: not produced -- no shot was accepted")
    return 0 if summary.reel_path is not None and not summary.failed else 1


def _cmd_inspect(args: argparse.Namespace) -> int:
    settings = _settings(args)
    layout = RunLayout(output_root=settings.paths.output_root, run_id=args.run_id)
    if not layout.run_dir.is_dir():
        print(f"error: no run directory at {layout.run_dir}", file=sys.stderr)
        return 2
    for line in summarise_run(layout):
        print(line)
    return 0


def _cmd_preflight(args: argparse.Namespace) -> int:
    settings = _settings(args)
    issues = asyncio.run(preflight(settings))
    if not issues:
        print("preflight: everything checks out")
        return 0
    try:
        assert_ready(issues)
    except ConfigurationError as exc:
        print(str(exc), file=sys.stderr)
    return 1


def _cmd_plan(args: argparse.Namespace) -> int:
    settings = _settings(args)
    if not args.script.is_file():
        print(f"error: script file {str(args.script)!r} does not exist", file=sys.stderr)
        return 2
    scene = asyncio.run(plan_script(settings, args.script.read_text()))
    total = sum(shot.duration_seconds for shot in scene.shots)
    print(f"{scene.title}: {len(scene.shots)} shots, {total:.0f}s")
    style = next((shot.style for shot in scene.shots if shot.style), "")
    if style:
        print(f"style: {style}")
    for shot in scene.shots:
        who = ", ".join(shot.characters) or "-"
        print(f"\n[{shot.index:02d}] {shot.duration_seconds:.0f}s  characters: {who}")
        print(f"     {shot.visual_prompt}")
        if shot.on_screen_text:
            print(f'     TEXT: "{shot.on_screen_text}"')
        for line in shot.dialogue:
            vo = " (V.O.)" if line.voice_over else ""
            print(f"     {line.character}{vo}: {line.text}")
    problems = faceless_on_screen(scene, AssetLibrary(settings.paths.asset_root))
    if problems:
        print("\nwarnings - fix these before filming, or the shots will fail:")
        for problem in problems:
            print(f"  {problem}")
    if args.json is not None:
        args.json.write_text(scene.model_dump_json(indent=2))
        print(f"\nsaved {args.json}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point. Takes argv so tests can call it without touching `sys.argv`."""
    args = build_parser().parse_args(argv)
    handlers = {
        "run": _cmd_run,
        "inspect": _cmd_inspect,
        "preflight": _cmd_preflight,
        "plan": _cmd_plan,
    }
    try:
        return handlers[args.command](args)
    except ConfigurationError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
