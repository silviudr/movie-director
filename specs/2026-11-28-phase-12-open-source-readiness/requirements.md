# Phase 12 - Open-source readiness: requirements

**Goal:** a stranger can clone the repository, get green, understand what it does and what it
needs, and use it without walking into a licence problem.

Decided with Silviu on 2026-11-28, with the first films scheduled on YouTube for 2026-11-30:

- The repository goes public together with the films.
- The README states that the pipeline drives MiniMax H3, whose community licence excludes the EU,
  UK, Korea and US (including displaying outputs there) and has an Acceptable Use Policy; users
  accept those terms themselves. This is the flow-down commitment made to MiniMax when applying
  for a licence.
- No personal setup in tracked files (home-folder paths, hosts, addresses); private material
  (source scripts, photos of real people, rendered films) is ignored by git.
- An example project, CI for the non-GPU suite, contribution notes and an up-to-date changelog.
- The git history is scanned for personal details before the flip; what to do about author emails
  in commit metadata is Silviu's decision.
