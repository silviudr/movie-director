# Changelog

## 2026-09-20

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
0b229ef6a14e59557cf86402fff114ff107f2eaa
13afebdfaaa6dee119df19784bb8c4461b208bd1
3e544aa85187e0f477180fcc5bf999a1cd67ad2e
abfc8d96ad10ba118bd472b3b3889a800994fd45
be391c3b4dd808e2ddc704c11a7f07569c8068e4
d08cd2e15566f8e6a9f6c12814c6f70d4bacfa5f
-->
