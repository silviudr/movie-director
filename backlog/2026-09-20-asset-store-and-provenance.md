# Asset Store & Provenance Layout

**Status:** *Partly settled.* The **layout** question was decided in Phase 8 (2026-09-20). The
**indexing** question was reviewed at its Phase 9 trigger and deliberately left open; the
trigger has moved to after the first real renders in Phase 11.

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

### Trigger history

**Phase 9 (Evaluator) — fired, decided "not yet" (2026-09-20).**

Scores now exist: every take gets an `evaluation.json` sidecar beside its clip, carrying
per-criterion scores, the threshold, and the evaluator's notes. So the *data* for an index is
being produced from this phase onward.

The index itself was not built. This note's own criterion was "after a dozen runs, is walking
the tree actually painful?" — and there have been zero runs against real models. Building a
query layer before anyone has wanted to query anything would be speculative, and the sidecars
mean nothing is being lost in the meantime.

**After the first real renders (Phase 11, 2026-09-26) — reviewed, still "not yet".**

One real run exists: four shots, five takes, five verdicts. `movie-director inspect` answered every
question about it directly from the sidecars, including which take failed and why. The pain an
index would relieve is *cross-run* querying, and there is exactly one run. The question stays open.

### Next trigger

**After a dozen real runs.** At that point there will be genuine runs with
genuine retries on disk, and the question becomes measurable rather than hypothetical: go and
try to answer "which shots failed the burned-in-text check, and how many retries did they
cost?" by hand. If that is annoying, build option B.
