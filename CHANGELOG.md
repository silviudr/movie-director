# Changelog

## 2026-09-20

- Add Pydantic data contracts: `Scene`, `Shot`, `Take`, `RenderResult`, `EvaluationReport`, all frozen and `extra="forbid"`
- Enforce caption safety as a schema invariant: four named lexical rules plus a word-level dialogue-leakage check
- Keep `Take.negative_prompt` a separate, unchecked field so suppression cues cannot weaken the rules
- Scaffold installable package: hatchling build, Python 3.12+, strict ruff and mypy, pytest with a deselected `gpu` marker
- Port the changelog skill and move the origin transcript into `docs/origin/`
- Raise the Python floor from 3.11 to 3.12 for PEP 695 type-parameter syntax
- Add the project constitution: mission, tech stack with ADR-001, and a twelve-phase roadmap
- Open two backlog questions with decision triggers: generator pluggability, asset store layout
- Adapt the course feature-spec skill to this project's stack and principle checks
