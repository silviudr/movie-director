# Contributing

Thanks for looking. movie-director is small and opinionated; these notes are what you need to
change it without fighting it.

## Before you start

- Read [`specs/mission.md`](specs/mission.md) (the five principles every change is checked
  against) and [`specs/tech-stack.md`](specs/tech-stack.md) (the stack and its decisions).
- Work is spec-driven: each phase has `requirements.md`, `plan.md` and `validation.md` under
  `specs/`. A larger change starts the same way - write down what it must do and how you will know
  it does, then build it.
- Open questions that were deliberately left open live in [`backlog/`](backlog/), each with the
  evidence that would settle it. If your change touches one, say so.

## The checks a change must pass

```bash
pip install -e ".[dev]"      # or: uv sync --extra dev
ruff check . && ruff format --check .
mypy                         # strict, package and tests
pytest                       # GPU-marked tests are deselected by default
```

CI runs the same on every pull request. The suite needs no GPU, no network and no ffmpeg: models
are faked at the HTTP layer and ffmpeg and the video generator are stand-in scripts under
`tests/fixtures/`. Keep it that way - a test that needs real weights is marked `@pytest.mark.gpu`.

Every fix in this codebase carries the story of the failure that motivated it, in the docstring or
comment next to it ("Found in the Three Deaths run: ..."). Please do the same: the next person to
touch that code needs to know why it is the way it is.

## Extension points

**Add a per-shot stage.** A stage is anything matching the `Stage` protocol in
[`pipeline/stage.py`](src/movie_director/pipeline/stage.py): a `name`, the `state` a shot occupies
while it runs, whether it needs the GPU to itself (`exclusive`), whether retries re-enter there
(`retry_entry` - exactly one stage per pipeline), and `async run(ctx) -> ctx`. The runner reads
those attributes; it never matches on stage names, so adding a stage does not mean editing the
runner. Wire it into `build_pipeline` in [`composition.py`](src/movie_director/composition.py),
the only module that reads configuration.

**Use a different language/vision server.** The Director and the Evaluator talk to a `ChatClient`
([`adapters/protocols.py`](src/movie_director/adapters/protocols.py)): `complete_structured` and
`complete_text`. The shipped `VllmClient` speaks the OpenAI-compatible API, so most servers work by
changing `base_url` and `model_id` in the config; another API needs another `ChatClient`.

**Use a different video model.** Rendering goes through a `VideoRenderer`
([`adapters/generator.py`](src/movie_director/adapters/generator.py)). The shipped
`SubprocessRenderer` writes a `GeneratorJob` to JSON and runs the script named in
`[generator] script_path` - by default `scripts/h3_comfyui.py`, which turns the job into a
MiniMax H3 prompt ([`adapters/h3_prompt.py`](src/movie_director/adapters/h3_prompt.py)) and a
ComfyUI workflow. To use another model, write another script that reads the same job file and
writes the clip to `output_path`. The job keeps visuals, dialogue, sound and intended on-screen text
in separate fields so that an adapter can lay them out however its model wants them.

**Change what the Director or the Evaluator is told.** Their prompts are in
[`stages/prompts.py`](src/movie_director/stages/prompts.py). Deterministic repairs of what the
Director returns (speaker bookkeeping, over-long shots, light in the eyes, ...) live next to the
draft models in [`stages/director.py`](src/movie_director/stages/director.py): prefer repairing a
reply over rejecting it, and checking it against the script over trusting it.

## Models and content

The code is MIT-licensed; the models it drives are not ours and carry their own licences - see
"Models, licences and credits" in the README. Do not add model weights, rendered films, or photos of
real people to the repository.
