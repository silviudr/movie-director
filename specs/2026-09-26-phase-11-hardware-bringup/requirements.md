# Requirements: Phase 11 — Hardware Bring-Up

> **Note on intake.** The user delegated approval for this phase ("you can approve what you need
> yourself") and asked for placeholder character assets. Decisions below are marked **[assumed]**.
> Exploratory bring-up on 2026-09-21 established most of the facts they rest on; see
> [Reality versus the mocks](#reality-versus-the-mocks).

## Scope

The first phase that touches real weights. The whole pipeline runs on the GX10 (`gx10-fab3`,
NVIDIA GB10, 121 GB unified memory) against real models: vLLM for the language and vision roles,
ComfyUI serving MiniMax-H3 NVFP4 for generation. The roadmap's own instruction is the heart of it:
**record what actually differed from the mocks, and fix the mocks to match.**

### In scope

| Deliverable | Detail |
|---|---|
| `adapters/h3_prompt.py` | Composes H3's sectioned prompt from a `GeneratorJob` — pure, fully unit-tested |
| `scripts/h3_comfyui.py` | The inference script: job file → ComfyUI workflow → clip at `output_path` |
| `scripts/workflows/h3_ref2va_turbo.json` | API-format ComfyUI graph, all core nodes |
| `Shot.music` | New optional field, carried through the Director and the job |
| `deploy/` | vLLM launch script and a reference `movie-director.toml` for the GX10 |
| `tests/gpu/` | `@pytest.mark.gpu` integration tests against the live services |
| Constitution amendments | `specs/tech-stack.md` models, ADR-002 |

### Explicitly NOT in scope

- Real character references. Placeholders are generated, so identity scoring is exercised but not
  meaningful — that is Phase 12 or later, with material the user supplies.
- Performance tuning beyond defaults that work.
- The artefact-indexing backlog question, whose trigger is *after* the first real renders; this
  phase produces them, and the question is reviewed at the end.

## Reality versus the mocks

| Assumption (Phases 1–10) | Reality on the GX10 | Consequence |
|---|---|---|
| Qwen 2.5 72B / 7B / VL on vLLM | Not on the box; NVFP4 Blackwell models are | Amend `tech-stack.md` |
| Generator is a local inference script | ComfyUI is a service; the script is its client | Ship the client in-repo — ADR-002 |
| `visual_prompt`, `dialogue`, `sound` stay separate to the process | H3 wants dialogue **inline**, marked `(S1): <d>[Lang] …</d>` | Composition moves into the script's composer — still at the adapter boundary |
| Negative prompt is a separate input | The turbo path's `BasicGuider` has no negative slot | Suppression becomes a sentence in the description |
| `sound` covers all audio | H3 separates `overall_soundscape` from `non_diegetic_music` | Add `Shot.music` |
| A model id identifies the model | Quantisation changes the denoising trajectory | `model_id` must name the quantisation |
| References are images | `MiniMaxH3ReferenceToVideo` also takes `ref_audios` | Voice clips become voice references |

### Found during bring-up (2026-09-26)

These surfaced only against real services. No mock could have produced them.

| Finding | Evidence | Fix |
|---|---|---|
| `response_format: json_schema` works on a real vLLM | A schema-valid `Scene` came back first try in 34 s — the Phase 5 decision holds | None needed |
| A real model forgets to list speakers in `characters` | Three consecutive replies omitted Marlowe, exhausting the re-ask budget | `DraftShot` *repairs* the bookkeeping instead of rejecting it |
| Re-asking can make a model **delete** content to satisfy a validator | One run "fixed" the speaker error by dropping the dialogue entirely | Same repair — removing the rejection removes the incentive |
| A real model sometimes omits dialogue in an otherwise valid reply | 2 of 15 replies dropped the script's only line; no validator on the reply can see it | Check the breakdown against the script's own dialogue and re-ask; **15/15** after |
| Screenplay capitals (`MARLOWE`) are a valid speaker name | The model is internally consistent; asset lookup slugifies | Case-insensitive matching when repairing |
| vLLM needs its venv's `bin/` on `PATH` | Startup died with `FileNotFoundError: ninja` *after* loading weights | `deploy/serve-vllm.sh` exports it |
| ComfyUI autogrow sockets are addressed as `group.prefixN` | `ref_images.ref_image_0` validated; the reference measurably changed the render | Encoded in `build_workflow` |
| A history entry can exist before a render completes | Found while writing the fake ComfyUI, not yet seen live | Only an explicit error status fails; otherwise keep polling |

The first three share a root cause, and it generalises Phase 6's lesson. Asking a model to keep two
fields mutually consistent, then rejecting it when it fails, invites it to satisfy the check by
throwing information away. Where the caller can derive consistency, it should.

The separation invariant is **vindicated**, not broken: producing `<d>[English] …</d>` requires
knowing which text is dialogue, which is only possible because it was never merged upstream.

## Decisions

- **[assumed] One vLLM server, one model, all three roles:** `nvidia/Qwen3.6-35B-A3B-NVFP4`. It
  carries vision, so it can evaluate as well as direct, and at ~22 GB it co-resides comfortably
  with H3's ~32 GB. The per-role config from Phase 4 stays, so splitting roles onto
  `Nemotron-3-Super-120B-A12B-NVFP4` later is a config change.
- **[assumed] Thinking is disabled per request** (`chat_template_kwargs: {enable_thinking:
  false}`) for structured calls, and vLLM runs with the `qwen3` reasoning parser so any reasoning
  that does appear never lands in `content`.
- **[assumed] The inference script ships in the repository** (ADR-002). Phase 1 said the repo would
  ship none, on the belief that the script *was* model code. It is not: it is a ~150-line HTTP
  client for a service, and every user of this model would need the same one.
- **[assumed] Prompt composition lives in the package**, in `adapters/h3_prompt.py`, typed and
  tested without a GPU. The script only fills the workflow template.
- **[assumed] `Shot.music: str = ""`**, additive with an empty default, so every existing test and
  fixture stays valid. Empty becomes `non_diegetic_music: None.`
- **[assumed] Placeholder assets are generated**: a flat-lit silhouette PNG per character, and for
  voice either a synthetic speech clip (if `espeak-ng` exists on the box) or a short tone. Voice
  references are sent to H3 regardless, because proving the `ref_audios` plumbing is the point.
- **[assumed] GPU tests are opt-in** via `MOVIE_DIRECTOR_GPU_CONFIG`, a path to a TOML config. With
  no variable set they are skipped as well as deselected, so they can never fail a CI run.

## Context

- **Principle 2** — the composer is where dialogue and picture meet. It is tested hard: dialogue
  lands only inside `<d>` markers, never as bare prose in the description.
- **Principle 3** — everything new that *can* run without a GPU does: the composer, the script
  (against a fake ComfyUI), the Director's thinking-off option.
- **Principle 4** — `model_id` becomes `MiniMax-H3-ref2va-pruned-NVFP4+turbo4`.

## Outcome of the first real run (2026-09-26)

`tests/gpu/test_live_pipeline.py` passed in 7 min 18 s: script text to a 26.4 s reel, 864×480 h264
with AAC audio normalised to -18.6 dB mean. Four shots; shot 002's first take scored 0.55 on
`visual_artifacts`, was reseeded and accepted -- the retry loop closed on real data.

Reading the frames rather than the scores, three **calibration** problems carry forward. None is a
plumbing failure; all were invisible until real output existed:

- **The evaluator is too lenient on identity and artefacts.** A visibly different Marlowe scored
  0.85-1.00 on character consistency; warped background detail scored 0.80. The 0.6 threshold and
  the scoring prompt both need work, ideally against real references rather than placeholders.
- **It did catch hallucinated signage.** An EXIT-like sign scored 0.70 on `burned_in_text` -- the
  criterion earns its place, though a sign that legible arguably should have failed.
- **Style drifts between shots.** Letterboxing and colour grade vary, because nothing asks the
  Director for a consistent look. A scene-level style field would carry it to every shot.
