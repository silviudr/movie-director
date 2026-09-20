# Asset Store & Provenance Layout

**Status:** Open question — deliberately not decided in the constitution (2026-09-20).
**Current assumption:** plain filesystem convention under a configurable asset root; no index.

## The question

How are shots, takes, seeds, prompts, reference images, and voice clips laid out and indexed?

Principle 4 of the mission requires that any artefact be reproducible from what we stored. A
filesystem convention satisfies that; it does not obviously satisfy *querying* it ("show every take
that failed the burned-in-text check", "which shots used reference image X").

## Options

### A. Filesystem convention only
`runs/<run-id>/shots/<shot-id>/takes/<seed>/` with a `take.json` sidecar per take.
- Simple, inspectable with `ls`, zero dependencies, diffable
- No querying; cross-run analysis means walking trees

### B. SQLite manifest alongside the files
Files as above, plus `runs/index.db` recording takes, seeds, scores, and asset digests.
- Queryable; natural home for evaluator scores and retry history
- One more thing to keep consistent with the filesystem; migrations to own

### C. Content-addressed store
Assets stored by digest, runs reference them.
- Deduplicates reference images across runs; strongest provenance story
- Least human-inspectable — hurts the open-source readability goal

## Lean

**A now, B when it hurts.** The sidecar JSON in option A is exactly what would be loaded into the
SQLite index later, so A does not foreclose B.

## What would settle it

Real usage: after a dozen runs with retries, is walking the tree actually painful?

## Decision trigger

Revisit when Phase 9 (Evaluator) lands — that is the point where per-take scores start accumulating
and the value of an index becomes measurable.
