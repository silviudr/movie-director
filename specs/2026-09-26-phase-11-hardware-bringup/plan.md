# Plan: Phase 11 — Hardware Bring-Up

## Group 1: Schema — `Shot.music`
1. `music: str = ""` on `Shot`, `DraftShot`, `GeneratorJob`; carried through `DraftShot.to_shot`
   and `build_job`. Caption-checked (music descriptions must not direct on-screen text either).
2. Director system prompt describes the `music` field.
3. Existing tests unchanged; new tests for the field's round trip.

## Group 2: H3 prompt composer
4. `adapters/h3_prompt.py` — `compose_h3_prompt(job) -> str` producing the three sections, speaker
   tags assigned per distinct character in order of first line, `<d>[Language] text</d>` per line,
   suppression sentence appended from the negative cues.
5. Tests: sections present and ordered; dialogue only inside markers; speaker tags stable; empty
   dialogue, sound and music handled; language configurable; suppression sentence present.

## Group 3: The ComfyUI client script
6. `scripts/workflows/h3_ref2va_turbo.json` — the graph proven on 2026-09-21, plus `LoadImage` /
   `LoadAudio` for references.
7. `scripts/h3_comfyui.py` — read job → upload references → fill template → `POST /prompt` → poll
   `/history` → download output to `job.output_path`. Exit codes: 0 ok, 2 bad job, 3 ComfyUI
   rejected the graph, 4 execution failed, 5 timed out.
8. Tests against a fake ComfyUI (`httpx.MockTransport`): happy path, node-error rejection,
   execution failure, output written where the job says.

## Group 4: Director on a real model
9. `VllmClient` passes per-role `extra_body` options; settings gain `chat_template_kwargs`.
10. Run the real Director on the box; record what it gets wrong.

## Group 5: Deployment and GPU tests
11. `deploy/serve-vllm.sh`, `deploy/gx10.toml`, `deploy/make_placeholders.py`.
12. `tests/gpu/` — Director against vLLM; one shot through the full pipeline to a reel.

## Group 6: Record reality
13. `specs/tech-stack.md` amended; ADR-002 added; README status; backlog indexing reviewed.
