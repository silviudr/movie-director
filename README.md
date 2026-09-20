# movie-director

A local-first, autonomous video generation pipeline: raw script text in, a finished,
audio-synchronised reel out — produced entirely on your own hardware.

The pipeline is the product. A Director model slices a script into fixed-length shots, an Asset
Manager binds character references and voice clips to each one, a video model renders them, an
Evaluator checks continuity and reseeds failures, and ffmpeg normalises and stitches the result.

> **Status: Phase 1 of 12 — project scaffold only.**
> None of the pipeline described above is implemented yet. This repository currently contains the
> project constitution, a phase roadmap, and an empty, fully-configured package. If you cloned this
> expecting a working tool, come back later.

## Requirements

- Python 3.12+
- ffmpeg on `PATH` (not yet used, required from Phase 9)

A GPU is **not** required to develop or test. The whole pipeline is built and verified against
mocked model adapters through Phase 10; real weights are first loaded in Phase 11.

## Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

`uv` is the recommended workflow, but nothing here requires it — plain `pip` is supported.

## Checks

```bash
pytest          # tests (GPU-marked tests deselected by default)
ruff check .    # lint
ruff format --check .
mypy            # strict, covers the package and the tests
```

## How this project is built

Spec-driven. Read these before changing anything:

| File | What it holds |
|---|---|
| [`specs/mission.md`](specs/mission.md) | Purpose, audience, and the five principles every phase is checked against |
| [`specs/tech-stack.md`](specs/tech-stack.md) | Pinned stack, stage-to-model map, ADR-001, and known gaps |
| [`specs/roadmap.md`](specs/roadmap.md) | The twelve phases, in order |
| [`specs/<date>-phase-N-*/`](specs/) | Per-phase requirements, plan, and validation criteria |
| [`backlog/`](backlog/) | Questions deliberately left open, each with a decision trigger |

## Licence

MIT — see [`LICENSE`](LICENSE).
