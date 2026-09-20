#!/usr/bin/env python3
"""Maintain CHANGELOG.md from git commit history.

Identity is the commit hash, not the date. The set of already-recorded hashes is kept in an HTML
comment at the foot of the file, which is invisible in rendered Markdown. That makes the script:

* idempotent -- re-running adds nothing;
* safe for same-day commits -- several merges on one date each get recorded, where date-based
  comparison silently dropped every commit sharing the newest recorded date;
* safe for hand-edited wording -- bullets you reword are matched by hash, not by text, so they are
  never re-added and never overwritten.
"""

import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

MARKER_RE = re.compile(r"<!--\s*changelog:recorded\s*(.*?)-->", re.DOTALL)
DATE_HEADING_RE = re.compile(r"^## (\d{4}-\d{2}-\d{2})\s*$")
HASH_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
SEP = "\x1f"


def git_log():
    """Return [(hash, date, subject)] for every non-merge commit, newest first."""
    result = subprocess.run(
        ["git", "log", "--no-merges", f"--format=%H{SEP}%ad{SEP}%s", "--date=short"],
        capture_output=True,
        text=True,
        check=True,
    )
    commits = []
    for line in result.stdout.strip().splitlines():
        parts = line.split(SEP)
        if len(parts) == 3:
            commits.append((parts[0], parts[1], parts[2]))
    return commits


def parse_changelog(text):
    """Return (sections, recorded_hashes).

    `sections` maps date -> list of bullet lines, preserving whatever wording is on disk.
    """
    recorded = set()
    match = MARKER_RE.search(text)
    if match:
        recorded = set(HASH_RE.findall(match.group(1)))

    sections = defaultdict(list)
    current = None
    for line in MARKER_RE.sub("", text).splitlines():
        heading = DATE_HEADING_RE.match(line)
        if heading:
            current = heading.group(1)
            sections.setdefault(current, [])
        elif current and line.startswith("- "):
            sections[current].append(line)
    return sections, recorded


def backfill_recorded(commits, sections):
    """Seed the hash set for a CHANGELOG written before this script grew markers.

    Everything dated at or before the newest existing heading is assumed already written up --
    which is exactly true for a file the previous date-based script produced.
    """
    if not sections:
        return set()
    newest = max(sections)
    return {h for h, date, _ in commits if date <= newest}


def render(sections, recorded):
    out = ["# Changelog\n"]
    for date in sorted(sections, reverse=True):
        bullets = sections[date]
        if not bullets:
            continue
        out.append(f"\n## {date}\n\n")
        out.extend(f"{b}\n" for b in bullets)
    out.append("\n<!-- changelog:recorded\n")
    out.extend(f"{h}\n" for h in sorted(recorded))
    out.append("-->\n")
    return "".join(out)


def main():
    changelog = Path("CHANGELOG.md")
    commits = git_log()
    if not commits:
        print("No commits found — nothing to write.")
        sys.exit(0)

    if changelog.exists():
        sections, recorded = parse_changelog(changelog.read_text())
        if not recorded:
            recorded = backfill_recorded(commits, sections)
            if recorded:
                print(f"Backfilled {len(recorded)} pre-existing commit(s) from dated headings.")
    else:
        sections, recorded = defaultdict(list), set()

    new = [(h, d, s) for h, d, s in commits if h not in recorded]
    if not new:
        changelog.write_text(render(sections, recorded))
        print("No new commits — CHANGELOG.md is up to date.")
        sys.exit(0)

    by_date = defaultdict(list)
    for commit_hash, date, subject in new:
        by_date[date].append(f"- {subject}")
        recorded.add(commit_hash)

    # git log is newest-first, so new bullets go above whatever the date already holds.
    for date, bullets in by_date.items():
        sections[date] = bullets + sections.get(date, [])

    changelog.write_text(render(sections, recorded))
    print(f"Added {len(new)} entr{'y' if len(new) == 1 else 'ies'} across {len(by_date)} date(s).")


if __name__ == "__main__":
    main()
