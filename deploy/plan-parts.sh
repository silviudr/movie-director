#!/usr/bin/env bash
# Plan every part of a multi-part film: the Director only, no rendering.
#
#   deploy/plan-parts.sh <film-dir>
#
# <film-dir> holds, for each part N:
#   part-N-<anything>.txt    the screenplay of that part
#   movie-director-<look>.toml, one config per look
#   parts.txt                one line per part: "<N> <look>", e.g. "2 noir"; # starts a comment
# Writes plan-part-N.json (the plan) and plan-part-N.txt (the printout) beside them. Up to four
# tries per part, because the Director occasionally drops a line; an existing plan is kept.
set -u
FILM="${1:?usage: plan-parts.sh <film-dir>}"
MD_HOME="${MD_HOME:-$HOME/movie-director}"
VLLM_URL="${VLLM_URL:-http://127.0.0.1:8000}"
cd "$MD_HOME"
for _ in $(seq 1 120); do curl -s -m 3 -o /dev/null "$VLLM_URL/v1/models" && break; sleep 5; done
grep -v '^\s*#' "$FILM/parts.txt" | while read -r n look; do
  [ -n "${n:-}" ] || continue
  if [ -f "$FILM/plan-part-$n.json" ]; then echo "part $n: plan exists, kept"; continue; fi
  script=$(ls "$FILM"/part-"$n"-*.txt)
  for try in 1 2 3 4; do
    if .venv/bin/movie-director --config "$FILM/movie-director-$look.toml" plan --script "$script" \
         --json "$FILM/plan-part-$n.json" > "$FILM/plan-part-$n.txt" 2>&1; then
      echo "$(date '+%F %T') part $n: planned on try $try: $(head -1 "$FILM/plan-part-$n.txt")"
      break
    fi
    echo "$(date '+%F %T') part $n: try $try failed: $(tail -c 300 "$FILM/plan-part-$n.txt" | tr '\n' ' ')"
  done
done
echo "$(date '+%F %T') planning finished"
