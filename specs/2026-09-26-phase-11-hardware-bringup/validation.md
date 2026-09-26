# Validation: Phase 11 — Hardware Bring-Up

## Automated (no GPU)
- [ ] `pytest`, `ruff check .`, `ruff format --check .`, `mypy` all exit 0
- [ ] GPU tests are skipped, not failed, when `MOVIE_DIRECTOR_GPU_CONFIG` is unset
- [ ] Composer: all three sections, in order; dialogue appears **only** inside `<d>` markers
- [ ] Composer: speaker tags stable per character; empty dialogue, sound and music handled
- [ ] `Shot.music` round-trips through Director draft → `Shot` → job → prompt
- [ ] Script against a fake ComfyUI: success writes the clip at `output_path`; node errors and
      execution failures give distinct non-zero exit codes

## On the GX10 (`pytest -m gpu`)
- [ ] vLLM serves the NVFP4 model and honours `response_format: json_schema`
- [ ] The real Director returns a valid `Scene` for the sample script, re-asks recorded if any
- [ ] One full run, script → reel, with native audio, no burned-in text visible in keyframes
- [ ] `take.json` records the quantised model id

## Manual
- [ ] Watch/listen to the reel; note what a person would reject
- [ ] Mismatches between mocks and reality listed in the requirements, and the mocks fixed
- [ ] Backlog indexing question reviewed against real run directories

## Definition of Done
All the above, roadmap Phase 11 ticked, CHANGELOG updated, merged and pushed.
