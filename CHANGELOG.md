# Changelog

## 2026-09-26

- Fix identity drift by binding references for every character a shot shows, not only speakers
- Keep one visual style across a scene, decided by the Director before any shot
- Calibrate the evaluator against real takes: severity scale, median of three judgements, best take kept when all are rejected, visible text a hard gate
- docs: update CHANGELOG for Phase 11
- Bring the pipeline up on an NVIDIA GB10: NVFP4 Qwen3.6 on vLLM for all language roles, MiniMax-H3 NVFP4 through ComfyUI for video with synchronised speech
- Compose H3's sectioned prompt with inline dialogue markers, and ship the ComfyUI client in the repo (ADR-002)
- Repair speaker bookkeeping instead of rejecting it, and check the Director's breakdown against the script's own dialogue

## 2026-09-20

- docs: update CHANGELOG for Phase 10
- Add post-production: two-pass loudness normalisation per clip, then stream-copy concatenation with a re-encode fallback
- Add the composition root and a `movie-director` CLI with `run`, `inspect` and `preflight`
- Add `--resume`, reusing takes already accepted on disk without introducing any state file
- docs: update CHANGELOG for Phase 9
- Add the Evaluator: ffmpeg keyframe extraction, one multimodal scoring call per take, and verdicts persisted as `evaluation.json`
- Verify caption safety *after* rendering via a first-class `burned_in_text` criterion that triggers a reseeded retry
- Share the bounded re-ask loop between Director and Evaluator, and move blocking file I/O off the event loop
- docs: update CHANGELOG for Phase 8
- Add the generator adapter and stage: a JSON job file, fixed argv with no shell, and distinct errors for exit, timeout and missing output
- Keep visual prompt, dialogue and sound separate all the way to the process boundary, with negative cues suppressing on-screen text
- Adopt the run output layout: `runs/<run-id>/shots/<shot-id>/takes/<seed>/` with a `take.json` sidecar; artefact *indexing* remains an open question
- docs: update CHANGELOG for Phase 7
- Add the Asset Manager: resolves characters to reference images and voice clips from a directory-per-character tree, hashing everything it binds
- Carry resolved asset paths and digests on `ShotContext`, preserved across retries
- docs: update CHANGELOG for Phase 6
- Add the Director stage: script text to a validated `Scene`, with a bounded re-ask loop that feeds validation errors back to the model
- Catch caption-safety violations at the wire boundary by validating the Director's reply exactly as `Shot` does, guarded by a parity test
- Rename `VllmSchemaError` to `SchemaValidationError` so stages branch on a contract, not on one server's class
- docs: update CHANGELOG for Phase 5
- Add the vLLM adapter: portable `json_schema` structured output, bounded retries on transient failures only, and multimodal messages
- Give schema errors model-readable `feedback`, so a rejected reply can be re-asked rather than blindly retried
- docs: update CHANGELOG for Phase 4
- Add layered configuration: explicit args > env > TOML > defaults, frozen `Settings`, redacted API keys
- Add on-demand preflight checks reporting every missing binary, script, or unreachable endpoint with a remedy
- docs: update CHANGELOG for Phase 3
- Add the per-shot state machine: explicit transition table, frozen `ShotContext`, `Stage` protocol
- Add a retry policy with deterministic reseeding, and a runner with bounded shot concurrency plus an exclusive generator lock
- Remove the last machine-specific path from the specs and record the private-to-public flip in Phase 12
- Fix the changelog script: key entries on commit hash so same-day commits are no longer lost
- Add Pydantic data contracts: `Scene`, `Shot`, `Take`, `RenderResult`, `EvaluationReport`, all frozen and `extra="forbid"`
- Enforce caption safety as a schema invariant: four named lexical rules plus a word-level dialogue-leakage check
- Keep `Take.negative_prompt` a separate, unchecked field so suppression cues cannot weaken the rules
- Scaffold installable package: hatchling build, Python 3.12+, strict ruff and mypy, pytest with a deselected `gpu` marker
- Port the changelog skill and move the origin transcript into `docs/origin/`
- Raise the Python floor from 3.11 to 3.12 for PEP 695 type-parameter syntax
- Add the project constitution: mission, tech stack with ADR-001, and a twelve-phase roadmap
- Open two backlog questions with decision triggers: generator pluggability, asset store layout
- Adapt the course feature-spec skill to this project's stack and principle checks

<!-- changelog:recorded
018fe4d741f0192507f70ec93dab965a2f682ef9
058f299b4f625e4c76498624e5e46a86079a7345
0b229ef6a14e59557cf86402fff114ff107f2eaa
13afebdfaaa6dee119df19784bb8c4461b208bd1
2a425cda15c6216d14b0f677d5f27b5ce29f3f99
3397b9b8d7fbedcd2c44d2988017efd446d1d0ae
389b0baf95648297cad37d1418696d6ec2988936
3e544aa85187e0f477180fcc5bf999a1cd67ad2e
3ee08e108690634b0d11530d363b523b5d8139ed
4df30aad3f99a83aa201f495a1da75fbaf07857b
5ac2a3630a5b2aac73c4a8d1127fa8b01bb673ed
5bd6f00a8f3fe12350a1317f000b22234f4ed900
6231537fd19d48d56f68612441d987eee28c44a0
64c89eb20773ce821929101f281a1f2ff9d476d3
64f30547b3a2be18b36a615033ba1c0c2e476cea
6d164c3ecc687cabef4d6670d1712c64c55c540d
6ef3424e7ce6252f5cfeb7705a6e0a28800c8c3a
709a655299cc0c240febc2b324265841c33ac565
71273b89220c70b0a832dc8710cae096ed9b2fa5
75f8539ad77b309577db72805ecd3e43b66f9f4d
8b7b9ca72f2fe5ef7f5c8bb453a03c4f4c338601
9d12b088116b4df3337ef0099ee3f4b1efe623f3
abfc8d96ad10ba118bd472b3b3889a800994fd45
b2cb579956fa87d3ae36bb46dd4070d2eb31d1fc
be391c3b4dd808e2ddc704c11a7f07569c8068e4
bf1a9809c91faa710304251de1c727cf126a544c
c1da8538652455adac0d91e0712d30eb150ace5f
cab6df80b178bbb31d6865c1f924bbfdf627786e
d08cd2e15566f8e6a9f6c12814c6f70d4bacfa5f
f9594810e91e7200ce8dc311477f7ee12160007b
-->
