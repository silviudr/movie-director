#!/usr/bin/env bash
# Film every part of a multi-part film from its reviewed plans, in order, then join the parts.
#
#   deploy/film-parts.sh <film-dir> <name>
#
# Uses <film-dir>/parts.txt and plan-part-N.json (see plan-parts.sh). Each part is run as
# "<name>-part-N" with --resume, so re-running skips every shot already accepted; the joined film
# is written to $MD_OUTPUT/<name>.mp4.
#
# Settings: MD_HOME ($HOME/movie-director), MD_OUTPUT ($HOME/md-output),
#           SEED (0) - give a new value to re-render shots with fresh seeds,
#           RETRY_SEED (unset) - if set, parts with failed shots get one more pass with it,
#           MOVIE_DIRECTOR_H3_STEPS (10) and MOVIE_DIRECTOR_H3_TURBO (0) - quality settings.
set -u
FILM="${1:?usage: film-parts.sh <film-dir> <name>}"
NAME="${2:?usage: film-parts.sh <film-dir> <name>}"
MD_HOME="${MD_HOME:-$HOME/movie-director}"
MD_OUTPUT="${MD_OUTPUT:-$HOME/md-output}"
export MOVIE_DIRECTOR_H3_STEPS="${MOVIE_DIRECTOR_H3_STEPS:-10}"
export MOVIE_DIRECTOR_H3_TURBO="${MOVIE_DIRECTOR_H3_TURBO:-0}"
cd "$MD_HOME"

film_part() {  # <part> <look> <seed>
  echo "$(date '+%F %T') part $1 ($2): starting (seed $3)"
  .venv/bin/movie-director --config "$FILM/movie-director-$2.toml" run \
    --plan "$FILM/plan-part-$1.json" --run-id "$NAME-part-$1" --resume --seed "$3"
  echo "$(date '+%F %T') part $1: exit $?"
}

parts=$(grep -v '^\s*#' "$FILM/parts.txt" | awk 'NF >= 2 {print $1 ":" $2}')
for p in $parts; do film_part "${p%%:*}" "${p#*:}" "${SEED:-0}"; done

# One more pass, with fresh seeds, for parts that still have failed shots. Every film so far needed
# it: a handful of shots miss all their tries on the first pass and usually land on the second.
if [ -n "${RETRY_SEED:-}" ]; then
  for p in $parts; do
    run="$MD_OUTPUT/runs/$NAME-part-${p%%:*}/run.json"
    if grep -q '"outcome": "failed"' "$run" 2>/dev/null; then
      film_part "${p%%:*}" "${p#*:}" "$RETRY_SEED"
    fi
  done
fi

list="$MD_OUTPUT/$NAME-reels.txt"
: > "$list"
for p in $parts; do
  reel="$MD_OUTPUT/runs/$NAME-part-${p%%:*}/reel.mp4"
  [ -f "$reel" ] && echo "file '$reel'" >> "$list"
done
ffmpeg -nostdin -y -v error -f concat -safe 0 -i "$list" -c copy "$MD_OUTPUT/$NAME.mp4" \
  && echo "$(date '+%F %T') film: $MD_OUTPUT/$NAME.mp4" \
  || echo "$(date '+%F %T') joining the parts failed"
