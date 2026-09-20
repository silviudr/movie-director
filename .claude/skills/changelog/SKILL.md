---
name: changelog
description: Maintains CHANGELOG.md in the project root using git commit history. Use when the user invokes /changelog, asks to "update the changelog", "generate a changelog", or wants to record what changed before merging a branch. Creates the file from scratch if it doesn't exist (all commits grouped by date); otherwise appends only commits newer than the last recorded date.
---

# Changelog Skill

## Workflow

1. Run the script from the project root:

```bash
python3 .claude/skills/changelog/scripts/changelog.py
```

The script is project-agnostic: it parses `git log` only, and has no dependency on the project's
language or toolchain.

2. The script handles every case automatically:
   - **No CHANGELOG.md**: reads full git history, writes the file with all dates
   - **CHANGELOG.md exists**: adds only commits whose hash is not already recorded, into the right
     date section (creating it if needed)
   - **CHANGELOG.md exists but predates hash tracking**: backfills the recorded set from the dated
     headings on first run, then proceeds normally

3. Review the output, edit bullet wording if needed, then commit `CHANGELOG.md` as part of the merge commit.

## Format

```markdown
# Changelog

## 2026-03-31

- Add responsive design to layout and CSS
- Add Vitest test suite for components and routes

## 2026-03-30

- Initial project scaffold
```

- One `# Changelog` title at the top
- Date headings as `## YYYY-MM-DD`, newest first
- Each commit is one bullet; wording may be cleaned up manually after generation
- A `<!-- changelog:recorded ... -->` block at the foot lists the commit hashes already written up.
  It is invisible in rendered Markdown. **Do not delete it** — without it the script falls back to
  backfilling from date headings, which is only approximate. Keep it in version control.

## Notes

- Run from the **project root** (same directory as `.git/`)
- Commit subjects come directly from `git log`; clean them up manually if needed
- **Rewording a bullet is safe.** Entries are matched by commit hash, never by text, so an edited
  bullet is neither re-added nor overwritten on the next run
- **Several commits on one date are safe.** Identity is the hash, so a second merge on the same day
  is picked up normally
- Merge commits are skipped (`--no-merges`) — they describe branch topology, not changes
- The script is idempotent: re-running when nothing is new leaves the entries untouched
