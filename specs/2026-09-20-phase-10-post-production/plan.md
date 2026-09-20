# Plan: Phase 10 — Post-Production & CLI

---

## Group 1: ffmpeg Additions

1. `adapters/ffmpeg.py`:
   - `LoudnessMeasurement` — frozen: `input_i`, `input_tp`, `input_lra`, `input_thresh`,
     `target_offset`
   - `async def measure_loudness(clip, *, ffmpeg, timeout_seconds)` — `loudnorm` with
     `print_format=json` to null output; parses the JSON object ffmpeg writes to stderr
   - `async def normalise_loudness(clip, destination, *, ffmpeg, measurement, target_i=-16.0,
     target_tp=-1.5, target_lra=11.0, timeout_seconds)` — second pass with measured values
   - `async def concat_clips(clips, destination, *, ffmpeg, workdir, timeout_seconds)` — writes a
     concat list file, tries `-c copy`, falls back to the concat filter on failure
   - all fixed argv, no shell

2. `storage.py` (additive): `normalised_dir`, `normalised_path(index, shot_id)`, `reel_path`,
   `concat_list_path`.

---

## Group 2: Post-Production

3. `stages/post.py` — `PostProduction`:
   - `__init__(layout, *, ffmpeg, timeout_seconds, target_i/tp/lra)`
   - `async def assemble(clips: Sequence[tuple[int, str, Path]]) -> Path` — normalises each clip
     in shot order into the run's `normalised/` directory, then concatenates into `reel.mp4`
   - an empty clip list raises a clear error rather than producing a zero-length reel

---

## Group 3: Composition Root

4. `composition.py`:
   - `build_pipeline(settings, layout, *, client_factory=None) -> tuple[Pipeline, list[closeable]]`
     — assembles asset manager, generator and evaluator from `Settings`
   - `find_accepted_take(layout, shot_id) -> tuple[int, Path] | None` — scans take directories for
     an `evaluation.json` whose report passed
   - `RunSummary` — `run_id`, `reel_path`, `accepted`, `failed`, `resumed`
   - `async def run_script(settings, script_text, *, run_id, resume=False, director_client=None,
     evaluator_client=None) -> RunSummary`
   - closes any clients it created; leaves injected ones alone, as Phase 5 established

---

## Group 4: CLI

5. `cli.py`:
   - `movie-director run --script FILE [--run-id ID] [--resume] [--config PATH]`
   - `movie-director inspect --run-id ID [--config PATH]`
   - `movie-director preflight [--config PATH]` — runs the Phase 4 checks and prints remedies
   - `main(argv=None) -> int`, so tests call it directly without touching `sys.argv`
   - failures print the error and return a non-zero code; no tracebacks for expected problems

6. `pyproject.toml`: `[project.scripts] movie-director = "movie_director.cli:main"`.

---

## Group 5: Tests

7. Extend `tests/fixtures/fake_ffmpeg.py` to understand loudnorm measurement (JSON on stderr),
   the normalisation pass, and both concat paths, with a directive to force the stream-copy path
   to fail so the fallback is exercised.

8. `tests/test_postproduction.py` — measurement parsed; each clip normalised in order; reel
   produced; stream-copy used when it works; re-encode fallback used when it does not; an empty
   clip list raises.

9. `tests/test_composition.py`:
   - a full run from script text to reel, all adapters faked, with one forced retry
   - failed shots are excluded from the reel but reported
   - **resume** skips a shot whose accepted take is on disk, and renders the rest
   - resume on an empty run directory behaves like a fresh run
   - injected clients are not closed; created ones are

10. `tests/test_cli.py` — `run` produces a reel and returns 0; `inspect` reports shots, seeds and
    verdicts; `preflight` reports issues and returns non-zero; a missing script file returns a
    clear error, not a traceback; `--help` works for every subcommand.

11. `README.md` — the no-GPU walkthrough, and what Phase 11 will change.
