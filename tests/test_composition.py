"""The composition root: a whole run from script text to reel, with everything faked."""

import sys
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from movie_director.adapters import HttpRetrySettings, VllmClient
from movie_director.composition import RunSummary, find_accepted_take, run_script
from movie_director.config import Settings, VllmRoleSettings, load_settings
from movie_director.storage import RunLayout
from tests.fixtures import load_fixture

FIXTURES = Path(__file__).parent / "fixtures"
Handler = Callable[[httpx.Request], httpx.Response]
NO_WAIT = HttpRetrySettings(max_attempts=1, initial_backoff_seconds=0.0, max_backoff_seconds=0.0)
SCRIPT = "INT. LOBBY - NIGHT\nMarlowe steps in from the rain."


def _settings(asset_tree: Path, tmp_path: Path) -> Settings:
    return load_settings(
        None,
        paths={
            "asset_root": str(asset_tree),
            "ffmpeg": str(FIXTURES / "fake_ffmpeg.py"),
            "ffprobe": str(FIXTURES / "fake_ffprobe.py"),
            "output_root": str(tmp_path / "out"),
        },
        generator={
            "script_path": str(FIXTURES / "fake_inference.py"),
            "python_executable": sys.executable,
            "model_id": "fake-video-model",
        },
        pipeline={"max_attempts": 3, "max_concurrent_shots": 2},
    )


def _client(role: str, *fixtures: str) -> tuple[VllmClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        name = fixtures[min(len(seen) - 1, len(fixtures) - 1)]
        return httpx.Response(200, json=load_fixture(f"vllm/{name}.json"))

    client = VllmClient(
        role,
        VllmRoleSettings(model_id="m"),
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        retry=NO_WAIT,
    )
    return client, seen


async def _run(
    asset_tree: Path,
    tmp_path: Path,
    *,
    verdicts: tuple[str, ...] = ("eval_pass",),
    run_id: str = "run-1",
    resume: bool = False,
) -> RunSummary:
    director, _ = _client("director", "director_valid")
    evaluator, _ = _client("evaluator", *verdicts)
    return await run_script(
        _settings(asset_tree, tmp_path),
        SCRIPT,
        run_id=run_id,
        resume=resume,
        base_seed=42,
        director_client=director,
        evaluator_client=evaluator,
    )


@pytest.mark.asyncio
async def test_a_full_run_produces_a_reel(asset_tree: Path, tmp_path: Path) -> None:
    summary = await _run(asset_tree, tmp_path)

    assert summary.scene_title == "Cold Open"
    assert summary.total_shots == 2
    assert len(summary.accepted) == 2
    assert summary.failed == ()
    assert summary.reel_path is not None
    assert summary.reel_path.is_file()
    assert summary.reel_path.read_bytes().startswith(b"REEL:")


@pytest.mark.asyncio
async def test_a_forced_retry_still_reaches_a_reel(asset_tree: Path, tmp_path: Path) -> None:
    """One take rejected for burned-in text, reseeded, then accepted."""
    summary = await _run(asset_tree, tmp_path, verdicts=("eval_burned_text", "eval_pass"))
    assert summary.reel_path is not None
    assert summary.reel_path.is_file()
    assert len(summary.accepted) == 2


@pytest.mark.asyncio
async def test_failed_shots_are_reported_and_excluded_from_the_reel(
    asset_tree: Path, tmp_path: Path
) -> None:
    summary = await _run(asset_tree, tmp_path, verdicts=("eval_drift",))
    assert summary.accepted == ()
    assert len(summary.failed) == 2
    assert summary.reel_path is None, "a reel of nothing should not be produced"


@pytest.mark.asyncio
async def test_the_run_directory_holds_takes_and_verdicts(asset_tree: Path, tmp_path: Path) -> None:
    summary = await _run(asset_tree, tmp_path)
    layout = RunLayout(output_root=tmp_path / "out", run_id=summary.run_id)
    for shot_id in summary.accepted:
        assert find_accepted_take(layout, shot_id) is not None


@pytest.mark.asyncio
async def test_resume_skips_shots_already_accepted(asset_tree: Path, tmp_path: Path) -> None:
    first = await _run(asset_tree, tmp_path, run_id="run-resume")
    assert len(first.accepted) == 2

    second = await _run(asset_tree, tmp_path, run_id="run-resume", resume=True)

    assert len(second.resumed) == 2, "both shots were already accepted on disk"
    assert second.accepted == ()
    assert second.reel_path is not None


@pytest.mark.asyncio
async def test_resume_without_prior_artifacts_behaves_like_a_fresh_run(
    asset_tree: Path, tmp_path: Path
) -> None:
    summary = await _run(asset_tree, tmp_path, run_id="never-run-before", resume=True)
    assert summary.resumed == ()
    assert len(summary.accepted) == 2


@pytest.mark.asyncio
async def test_resume_adds_no_state_file(asset_tree: Path, tmp_path: Path) -> None:
    """ADR-001: the artefacts are the state. `run.json` is a record of decisions, not state --
    resume never reads it, which is proven by deleting it and resuming anyway."""
    summary = await _run(asset_tree, tmp_path, run_id="run-state")
    layout = RunLayout(output_root=tmp_path / "out", run_id=summary.run_id)
    top_level = {p.name for p in layout.run_dir.iterdir()}
    assert top_level <= {"shots", "normalised", "reel.mp4", "concat.txt", "run.json"}

    (layout.run_dir / "run.json").unlink()
    resumed = await _run(asset_tree, tmp_path, run_id="run-state", resume=True)
    assert len(resumed.resumed) == len(summary.accepted)


@pytest.mark.asyncio
async def test_injected_clients_are_not_closed(asset_tree: Path, tmp_path: Path) -> None:
    director, _ = _client("director", "director_valid")
    evaluator, _ = _client("evaluator", "eval_pass")
    await run_script(
        _settings(asset_tree, tmp_path),
        SCRIPT,
        run_id="run-clients",
        director_client=director,
        evaluator_client=evaluator,
    )
    assert not director._client.is_closed
    assert not evaluator._client.is_closed


@pytest.mark.asyncio
async def test_find_accepted_take_ignores_rejected_ones(asset_tree: Path, tmp_path: Path) -> None:
    summary = await _run(asset_tree, tmp_path, verdicts=("eval_drift",), run_id="run-rejected")
    layout = RunLayout(output_root=tmp_path / "out", run_id=summary.run_id)
    for shot_id in summary.failed:
        assert find_accepted_take(layout, shot_id) is None


@pytest.mark.asyncio
async def test_every_run_records_its_per_shot_decisions(asset_tree: Path, tmp_path: Path) -> None:
    import json

    summary = await _run(
        asset_tree, tmp_path, verdicts=("eval_drift", "eval_pass"), run_id="run-dec"
    )
    layout = RunLayout(output_root=tmp_path / "out", run_id=summary.run_id)
    record = json.loads((layout.run_dir / "run.json").read_text())
    assert set(record["shots"]) == set(summary.accepted) | set(summary.failed)
    assert all(
        d["outcome"] in {"accepted", "best_of_n", "failed"} for d in record["shots"].values()
    )
    from movie_director.composition import summarise_run

    assert any("decisions:" in line for line in summarise_run(layout))


def test_a_saved_plan_takes_this_runs_ids() -> None:
    from movie_director.composition import rekey_scene
    from movie_director.schemas.scene import Scene

    plan = Scene.model_validate(
        {
            "id": "plan",
            "title": "Cold Open",
            "source_text": SCRIPT,
            "shots": [
                {
                    "id": f"plan-shot-{i:03d}",
                    "index": i,
                    "visual_prompt": "A man waits by a window.",
                    "duration_seconds": 4.0,
                }
                for i in range(2)
            ],
        }
    )
    scene = rekey_scene(plan, "v3")
    assert scene.id == "v3"
    assert [s.id for s in scene.shots] == ["v3-shot-000", "v3-shot-001"]
    assert scene.shots[1].visual_prompt == plan.shots[1].visual_prompt


@pytest.mark.asyncio
async def test_resume_keeps_a_take_accepted_as_the_best_of_n(
    asset_tree: Path, tmp_path: Path
) -> None:
    """A best-of-N take failed its own verdict, so resume used to render the shot again."""
    settings = _settings(asset_tree, tmp_path)
    settings = settings.model_copy(
        update={"pipeline": settings.pipeline.model_copy(update={"accept_best_floor": 0.3})}
    )

    evaluations: list[int] = []

    async def run(*, resume: bool) -> RunSummary:
        director, _ = _client("director", "director_valid")
        evaluator, seen = _client("evaluator", "eval_drift")
        summary = await run_script(
            settings,
            SCRIPT,
            run_id="run-best",
            resume=resume,
            director_client=director,
            evaluator_client=evaluator,
        )
        evaluations.append(len(seen))
        return summary

    first = await run(resume=False)
    assert len(first.accepted) == 2, "both shots kept as the best of their rejected takes"

    second = await run(resume=True)
    assert len(second.resumed) == 2
    assert evaluations[-1] == 0, "nothing was rendered or judged again"


@pytest.mark.asyncio
async def test_a_rerun_without_resume_forgets_old_best_of_n_markers(
    asset_tree: Path, tmp_path: Path
) -> None:
    """Re-rendering the same run overwrites the same seeds; a leftover marker would make a later
    resume trust whatever the new take is."""
    settings = _settings(asset_tree, tmp_path)
    settings = settings.model_copy(
        update={"pipeline": settings.pipeline.model_copy(update={"accept_best_floor": 0.3})}
    )

    async def run(verdict: str) -> None:
        director, _ = _client("director", "director_valid")
        evaluator, _ = _client("evaluator", verdict)
        await run_script(
            settings,
            SCRIPT,
            run_id="run-stale",
            director_client=director,
            evaluator_client=evaluator,
        )

    await run("eval_drift")
    run_dir = RunLayout(output_root=tmp_path / "out", run_id="run-stale").run_dir
    assert list(run_dir.glob("shots/*/takes/*/kept.json")), "best-of-N takes were marked"
    await run("eval_pass")
    assert not list(run_dir.glob("shots/*/takes/*/kept.json"))


def test_a_plan_warns_about_characters_on_screen_without_a_face(asset_tree: Path) -> None:
    from movie_director.composition import faceless_on_screen
    from movie_director.schemas.scene import Scene
    from movie_director.stages.assets import AssetLibrary

    scene = Scene.model_validate(
        {
            "id": "p",
            "title": "T",
            "source_text": "",
            "shots": [
                {
                    "id": "p-shot-000",
                    "index": 0,
                    "visual_prompt": "Marlowe and a stranger at the bar",
                    "characters": ["Marlowe", "Stranger"],
                },
                {
                    "id": "p-shot-001",
                    "index": 1,
                    "visual_prompt": "Rain on the window",
                    "dialogue": [
                        {"character": "Narrator", "text": "It rained.", "voice_over": True}
                    ],
                    "characters": ["Narrator"],
                },
            ],
        }
    )
    assert faceless_on_screen(scene, AssetLibrary(asset_tree)) == [
        "shot 00: Stranger is on screen but has no face"
    ]


def test_a_plan_warns_about_voices_laid_over_another_face_and_garbled_speech(
    asset_tree: Path,
) -> None:
    from movie_director.composition import plan_warnings
    from movie_director.schemas.scene import Scene
    from movie_director.stages.assets import AssetLibrary

    def shot(
        index: int, prompt: str, dialogue: list[dict[str, object]], chars: list[str]
    ) -> dict[str, object]:
        return {
            "id": f"p-shot-{index:03d}",
            "index": index,
            "visual_prompt": prompt,
            "dialogue": dialogue,
            "characters": chars,
        }

    scene = Scene.model_validate(
        {
            "id": "p",
            "title": "T",
            "source_text": "",
            "shots": [
                # Marlowe has a face: his phone line over Evelyn should show him instead.
                shot(
                    0,
                    "Dr. Evelyn Watts holds the phone",
                    [{"character": "Marlowe", "text": "Come now.", "voice_over": True}],
                    ["Marlowe", "Dr. Evelyn Watts"],
                ),
                # The narrator has no face: nothing better to do, no warning.
                shot(
                    1,
                    "Marlowe at the window",
                    [{"character": "Narrator", "text": "It rained.", "voice_over": True}],
                    ["Narrator", "Marlowe"],
                ),
                shot(
                    2,
                    "Marlowe's face glitches as if the feed is corrupting",
                    [{"character": "Marlowe", "text": "Still warm."}],
                    ["Marlowe"],
                ),
                # Glitching in a silent shot is fine.
                shot(3, "The book glitches out of existence", [], []),
            ],
        }
    )
    assert plan_warnings(scene, AssetLibrary(asset_tree)) == [
        "shot 00: Marlowe speaks off-screen over Dr. Evelyn Watts, who may get the voice - "
        "show Marlowe speaking instead",
        'shot 02: "corrupting, glitches" in a shot with spoken lines may garble the speech - '
        "keep the effect out of the spoken shot",
    ]
