#!/usr/bin/env bash
# Render every H3 job file in a folder - used for casting: speaking close-ups that become a
# character's face and voice, and empty locations that become scene references.
#
#   deploy/render-jobs.sh <jobs-dir>
#
# Each *.json is a generator job (the format scripts/h3_comfyui.py reads); its output_path says
# where the clip goes. A job whose clip already exists is skipped, so re-running is safe.
# Settings: MD_HOME ($HOME/movie-director), MOVIE_DIRECTOR_H3_STEPS (10), MOVIE_DIRECTOR_H3_TURBO (0).
set -u
JOBS="${1:?usage: render-jobs.sh <jobs-dir>}"
MD_HOME="${MD_HOME:-$HOME/movie-director}"
export MOVIE_DIRECTOR_H3_STEPS="${MOVIE_DIRECTOR_H3_STEPS:-10}"
export MOVIE_DIRECTOR_H3_TURBO="${MOVIE_DIRECTOR_H3_TURBO:-0}"
cd "$MD_HOME"
for job in "$JOBS"/*.json; do
  name=$(basename "$job" .json)
  out=$(python3 -c "import json, sys; print(json.load(open(sys.argv[1]))['output_path'])" "$job")
  if [ -f "$out" ]; then echo "$(date '+%F %T') $name: already rendered"; continue; fi
  mkdir -p "$(dirname "$out")"
  s=$(date +%s)
  if .venv/bin/python scripts/h3_comfyui.py "$job"; then r=ok; else r="FAILED ($?)"; fi
  echo "$(date '+%F %T') $name: $r in $(( $(date +%s) - s ))s"
done
echo "$(date '+%F %T') all jobs done"
