# Asset Store & Provenance Layout

**Status:** *Partly settled.* The **layout** question was decided in Phase 8 (2026-09-20). The
**indexing** question remains open, with its trigger unchanged at Phase 9.

This note originally bundled two things. Separating them is what makes the remaining question
answerable.

---

## 1. Layout — DECIDED (Phase 8)

> How are shots, takes, seeds and prompts laid out on disk?

**Option A adopted**, matching this note's own earlier lean ("A now, B when it hurts"):

```
<output_root>/runs/<run-id>/shots/<shot-id>/takes/<seed>/
    job.json    what was sent to the generator
    clip.mp4    what came back
    take.json   the Take record: seed, model id, resolved prompt, asset digests
```

Implemented as `movie_director.storage.RunLayout`. Path segments are slugified, so a shot id can
never escape its run directory.

**Input** assets are separate and were settled in Phase 7: `<asset_root>/characters/<slug>/`.

**Why it was decided early.** Phase 8 had to write rendered clips somewhere, and the user chose to
adopt the convention rather than defer behind a path-strategy indirection. Choosing a real layout
beat inventing an abstraction to avoid choosing one.

---

## 2. Indexing — STILL OPEN

> How are artefacts queried across runs?

A filesystem tree satisfies reproducibility. It does not answer questions like:

- "Show every take that failed the burned-in-text check."
- "Which shots used reference image X?"
- "How many retries did this run cost, and on which shots?"

Nothing in Phase 8 makes those answerable; they still mean walking trees and parsing every sidecar.

### Options

| | Approach | Trade-off |
|---|---|---|
| **B** | SQLite manifest at `runs/index.db` alongside the files | Queryable; natural home for evaluator scores and retry history. One more thing to keep consistent with the filesystem, and migrations to own |
| **C** | Content-addressed store, runs referencing digests | Strongest provenance, deduplicates references across runs. Least human-inspectable, which cuts against the open-source readability goal |
| — | Do nothing; walk the tree when needed | Free. Fine until it is not |

### Why B is still viable

`take.json` was deliberately given the shape an index would be built from. Adopting A foreclosed
nothing: populating a SQLite index is a matter of reading sidecars that already exist.

### What would settle it

Real usage. After a dozen runs with retries and evaluator scores on disk, is walking the tree
actually painful?

### Decision trigger

**Phase 9 (Evaluator)** — unchanged. That is where per-take scores start accumulating and the value
of an index stops being hypothetical.
