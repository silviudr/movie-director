# Requirements: Phase 8 — Generator Adapter & Stage

## Scope

The component that actually asks for a clip. Still entirely mocked: no weights are loaded, but the
subprocess mechanics, the job contract, the output layout and every failure path are real.

### In scope

| Module | Contents |
|---|---|
| `storage.py` | `RunLayout` — the on-disk convention for runs, shots and takes |
| `adapters/generator.py` | `GeneratorJob` and friends, `VideoRenderer`, `SubprocessRenderer` |
| `adapters/errors.py` | generator failure types (additive) |
| `stages/generator.py` | `GeneratorStage` — the first `exclusive` stage |

### Explicitly NOT in scope

- No real inference script. The repository does not ship one; `generator.script_path` points at
  whatever the user installs, and Phase 11 wires a real one.
- No keyframe extraction or evaluation — Phase 9.
- No stitching — Phase 10.

## Decisions

Three questions were put to the user. Two took the recommended option; the third did not, and that
one changes the backlog.

- **A JSON job file, passed as a single path argument.** Prompts contain quotes, newlines and
  apostrophes, and argv escaping is a class of bug worth designing out rather than debugging. The
  file is also provenance: when a render looks wrong at Phase 11 you can read exactly what was
  asked for and replay it by hand.

- **The job file keeps visual, dialogue and sound separate.** The inference script does the final
  model-specific formatting. This carries Principle 2's separation all the way to the GPU boundary,
  and avoids baking in a guess about H3's real interface that could not be checked until Phase 11.
  Merging those fields is precisely the operation the invariant exists to control, so the further
  down it happens, the smaller the surface where it can go wrong.

- **The output layout is adopted now** — the user chose this over deferring it.
  `<output_root>/runs/<run-id>/shots/<shot-id>/takes/<seed>/` with `clip.mp4` and a `take.json`
  sidecar, which is option A from the backlog note.

### What that does, and does not, do to the backlog question

`backlog/2026-09-20-asset-store-and-provenance.md` bundled two questions:

1. **How are artefacts laid out on disk?** — **settled here.** Option A, as the note's own lean
   predicted ("A now, B when it hurts").
2. **How are they indexed for querying?** — **still open.** "Show every take that failed the
   burned-in-text check" is not answerable by walking a tree, and nothing in this phase makes it
   so. The note is updated to record part 1 as decided and keep part 2 open, with its trigger still
   at Phase 9 where scores begin to accumulate.

The `take.json` sidecar is deliberately the shape that would be loaded into an index later, so
adopting A still does not foreclose B.

### On the `VideoRenderer` Protocol

`specs/tech-stack.md` says every adapter sits behind a Protocol with a mock implementation.
`backlog/2026-09-20-generator-pluggability.md` says not to introduce a `VideoGenerator` abstraction
until after Phase 11. These are not in conflict, because they are about different things:

- The Protocol here is a **narrow test and substitution seam** for one operation: given a job,
  produce a clip. That satisfies the stack rule.
- The backlog question is about **pipeline shape** — whether Wan or HunyuanVideo can substitute for
  H3 at all, given that only H3 produces synchronised dialogue natively and the others would force
  an additional audio stage. A Protocol does not answer that, and introducing one does not close it.

The backlog note is left open and unchanged.

### Consequent design choices

- **The subprocess path is tested for real.** Tests spawn an actual interpreter running a fake
  inference script from `tests/fixtures/`, the same philosophy as Phase 5's `MockTransport`: the
  real `create_subprocess_exec` code runs, rather than a stand-in for it.
- **`create_subprocess_exec`, never a shell.** Prompt text reaches the process through a file, and
  the argument vector is fixed. There is no interpolation anywhere.
- **Negative cues live in the job, not the visual prompt.** `DEFAULT_NEGATIVE_PROMPT` names the
  things that must not appear — subtitles, captions, on-screen text, watermarks. Phase 2 made
  `Take.negative_prompt` a separate unchecked field for exactly this.
- **Seeds come from the context**, which Phase 3's `RetryPolicy` already derived. The generator
  never invents one.
- **`GeneratorStage` is `exclusive` and is the `retry_entry`.** The Phase 3 GPU lock finally has a
  real user.

## Context

### Mission principles in play

- **Principle 2** — the separation survives to the last possible boundary.
- **Principle 4** — the job file, the seed, the model id and the asset digests are all recorded in
  `Take`, and the sidecar puts them on disk next to the clip they produced.
- **Principle 3** — every failure path (non-zero exit, missing output, timeout) is reachable with
  no GPU.
