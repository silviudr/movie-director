# Generator Pluggability

**Status:** Open question — deliberately not decided in the constitution (2026-09-20).
**Current assumption:** MiniMax H3 is the generator. `adapters/h3.py` is concrete, not behind a Protocol.

## The question

Should a `VideoGenerator` Protocol be introduced so Wan 2.1 or HunyuanVideo can substitute for H3?

## Why it was deferred

Abstracting over exactly one implementation produces the wrong abstraction. We do not yet know
which parts of the H3 invocation are H3-specific and which are general — that only becomes visible
once a real render has run (Phase 11).

## Candidates

| Model | Params | Native synced audio | Notes |
|---|---|---|---|
| MiniMax H3 | ~33B | Yes | Current assumption; audio+video in one pass |
| Wan 2.1 | 14B | No | Lighter; dialogue generated separately |
| HunyuanVideo | — | No | Runs well locally; separate audio step |

Only H3 produces synchronised dialogue natively. The others force an additional audio stage, which
is a *pipeline shape* difference, not just an adapter swap — this is the main reason a naive
Protocol would be the wrong seam.

## What would settle it

- A completed Phase 11 run showing which arguments, seeds, and output conventions are H3-specific
- Whether the extra audio stage for non-H3 models is acceptable complexity
- Whether H3's licence and weight availability hold up

## Decision trigger

Revisit immediately after Phase 11 bring-up, before Phase 12 freezes the public extension points.
