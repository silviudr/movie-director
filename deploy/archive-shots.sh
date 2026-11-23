#!/usr/bin/env bash
# Move shots of a run aside so that `run --resume` renders them again; the rest are kept.
#
#   deploy/archive-shots.sh <run-id> <shot-index> [<shot-index> ...]
#
# Shots move to $MD_OUTPUT/runs/<run-id>-archive-<timestamp>/, with a copy of the run's current
# reel.mp4 and run.json, so nothing is lost. Then re-run the part with --resume and a new --seed
# (film-parts.sh: SEED=1000) to give the archived shots fresh takes.
set -eu
RUN="${1:?usage: archive-shots.sh <run-id> <shot-index> ...}"; shift
[ $# -gt 0 ] || { echo "give at least one shot index" >&2; exit 2; }
MD_OUTPUT="${MD_OUTPUT:-$HOME/md-output}"
dir="$MD_OUTPUT/runs/$RUN"
archive="$MD_OUTPUT/runs/$RUN-archive-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$archive"
for f in reel.mp4 run.json; do [ -f "$dir/$f" ] && cp "$dir/$f" "$archive/"; done
for i in "$@"; do
  shot=$(printf '%s-shot-%03d' "$RUN" "$i")
  if [ -d "$dir/shots/$shot" ]; then mv "$dir/shots/$shot" "$archive/"; echo "archived $shot"
  else echo "no such shot: $shot" >&2; fi
done
echo "archive: $archive"
