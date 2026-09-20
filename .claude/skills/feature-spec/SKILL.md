---
name: feature-spec
description: Kicks off a new movie-director phase by finding the next incomplete phase in specs/roadmap.md, creating a git branch, interviewing the user about scope/decisions/context, and writing a dated spec directory under specs/ containing plan.md, requirements.md, and validation.md. Trigger when the user says "feature spec", "next phase", "start the next phase", or invokes /feature-spec.
---

# Feature Spec

## Workflow

### 1. Find the next phase

Read `specs/roadmap.md`. The next phase is the first section whose items are all `[ ]`. Note its
name and number to derive the branch and directory name.

### 2. Create the branch

```
git checkout -b phase-N-<kebab-name>
```

### 3. Interview the user — BEFORE writing any files

Use `AskUserQuestion` with exactly **3 questions in one call**:

| Header | Question focus |
|--------|---------------|
| **Scope** | What this phase builds — modules, schemas, interfaces, behaviour; and what it explicitly defers |
| **Decisions** | Key implementation choices — structure, naming, error handling, how far to push the abstraction |
| **Context** | Constraints shaping the spec — open questions, dependencies on later phases, anything from `backlog/` |

Do **not** write any files until the user has answered all three questions.

### 4. Read guidance files

Read `specs/mission.md` and `specs/tech-stack.md` before drafting. Check `backlog/` for an open
question that touches this phase — if one does, say so in the spec's Context section rather than
silently deciding it.

### 5. Create the spec directory

Name: `specs/YYYY-MM-DD-phase-N-<feature-name>/` using today's date.

#### `requirements.md`
- **Scope**: what is and is not included; module/schema table where applicable
- **Decisions**: choices made and why (draw from the user's answers)
- **Context**: which mission principles apply, stack pointers, existing patterns to follow,
  relevant `backlog/` notes, out-of-scope list

#### `plan.md`
- Numbered task groups, each independently implementable
- Typical shape for this project: **Schemas → Adapters → Stage/Pipeline wiring → Config → Tests**
- Each group has numbered sub-tasks

#### `validation.md`
- **Automated**: `pytest` passes, `ruff check` clean, `mypy movie_director` clean; plus the
  specific assertions this phase requires
- **Manual**: what to run and observe by hand
- **Principle check**: see below — every phase must be checked against it
- **Definition of done**

## Principle check — include in every `validation.md`

Drawn from `specs/mission.md`. Include the items that apply to the phase:

- [ ] **Caption safety** — visual prompt strings never carry dialogue text; separation is enforced
      by the schema, and composition happens only at an adapter boundary
- [ ] **No GPU required** — nothing added in this phase makes the test suite need a GPU or a
      network (Phases 1–10). GPU-dependent tests are marked `@pytest.mark.gpu`
- [ ] **Reproducibility** — any new artefact records seed, model id, resolved prompt, and input
      asset digests
- [ ] **Nothing machine-specific** — no hardcoded paths, hostnames, or model names; it all goes
      through configuration
- [ ] **Narrow interfaces** — new stages/adapters sit behind a Protocol with a mock implementation

## Constraints

- Respect `specs/tech-stack.md` — no new runtime dependencies without explicit user approval.
  Runtime deps are `pydantic`, `pydantic-settings`, `httpx`. Everything else is dev-only.
- **ADR-001 holds**: orchestration is plain `asyncio` + an explicit `StageState` enum. Do not
  introduce a workflow framework.
- Python 3.11+, `src/` layout, package `movie_director`.
- Follow conventions already established in the codebase.
- Keep phase scope focused and independently mergeable.
- If a phase turns out to need a decision parked in `backlog/`, surface it to the user — do not
  resolve it inside a feature spec.
