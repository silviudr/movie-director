# Requirements: Phase 10 — Post-Production & CLI

## Scope

The last mile: accepted clips become a finished reel, and the whole pipeline becomes something you
can run from a terminal. This is also the **composition root** — the first place `Settings` is
wired to every stage.

### In scope

| Module | Contents |
|---|---|
| `adapters/ffmpeg.py` | loudness measurement, normalisation, concatenation (additive) |
| `stages/post.py` | `PostProduction` — run-level assembly |
| `composition.py` | `build_pipeline`, `run_script`, `RunSummary` — the composition root |
| `cli.py` | `argparse` entry point: `run`, `inspect` |
| `storage.py` | reel and normalised-clip paths (additive) |
| `README.md` | the no-GPU walkthrough |

### Explicitly NOT in scope

- No real models. Phase 11 is the first time weights load.
- No CI. Phase 12.

## Decisions

Three questions were put to the user; all three took the recommended option.

- **Two-pass `loudnorm` per accepted clip.** Measure, then apply with the measured values, as EBU
  R128 is actually meant to work. Levels match between shots, which is what makes a cut feel
  continuous — a quiet shot next to a loud one is the problem worth solving, and normalising the
  finished reel would leave it exactly as it was.

- **Stream-copy concatenation with a re-encode fallback.** One model produced every clip, so the
  concat demuxer with `-c copy` will almost always work and is instant and lossless. When it does
  not, the concat filter re-encodes rather than ending the run at its very last step.

- **`resume` means reusing accepted takes already on disk**, not durable execution.

### Reconciling resume with ADR-001

ADR-001 rejected a workflow engine and durable execution, and said "durable execution across
process restarts is not a requirement". Resume as implemented here does not contradict that,
and the distinction is worth stating precisely:

- **What ADR-001 rejected:** a run log or state machine snapshot that a scheduler replays to
  reconstruct in-flight execution, with the consistency problems that come with it.
- **What this is:** idempotent artefact reuse. The run directory already records, per shot, which
  seeds were rendered and which verdict each received. A resumed run re-derives everything cheap
  (the shot list, the asset binding) and skips only the expensive thing — a render whose take was
  already accepted. Nothing new is written to track progress; the artefacts *are* the state.

If a resumed run finds nothing on disk it behaves exactly like a fresh one. No state file exists to
go stale, and deleting the run directory is a complete reset.

### Consequent design choices

- **Post-production is run-level**, like the Director. It consumes accepted renders and has no
  `StageState`, exactly as Phase 3 anticipated.
- **The composition root is a module, not a class.** `build_pipeline(settings, layout)` assembles
  the five stages from settings; `run_script` drives Director → runner → post-production. Keeping
  it a function means the CLI is thin and the whole flow is testable without argv.
- **A shot counts as already done when its take directory holds an `evaluation.json` that
  passed.** That is the same artefact the Evaluator writes in Phase 9, so resume needs no new
  bookkeeping.
- **The CLI ships as a console script** (`movie-director`) via `[project.scripts]`. No new
  dependency — `argparse` is stdlib, as Phase 4 decided.
- **`inspect` reads the run directory** and reports shots, takes, seeds and verdicts. It is also
  the honest answer to the backlog indexing question for now: if this command becomes painful to
  use across runs, that is the evidence option B needs.

## Context

### Mission principles in play

- **Principle 3** — the headline deliverable is a complete run, script text to finished reel, with
  no GPU and no network.
- **Principle 4** — a reel can be traced back through normalised clips to takes to seeds.
- **Open-source audience** — after this phase, `pip install -e ".[dev]" && movie-director run
  --script ...` is the whole story.
