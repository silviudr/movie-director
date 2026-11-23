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
#           MOVIE_DIRECTOR_H3_STEPS (10) and MOVIE_DIRECTOR_H3_TURBO (0) - quality settings.
set -u
FILM="${1:?usage: film-parts.sh <film-dir> <name>}"
NAME="${2:?usage: film-parts.sh <film-dir> <name>}"
MD_HOME="${MD_HOME:-$HOME/movie-director}"
MD_OUTPUT="${MD_OUTPUT:-$HOME/md-output}"
export MOVIE_DIRECTOR_H3_STEPS="${MOVIE_DIRECTOR_H3_STEPS:-10}"
export MOVIE_DIRECTOR_H3_TURBO="${MOVIE_DIRECTOR_H3_TURBO:-0}"
cd "$MD_HOME"
list="$MD_OUTPUT/$NAME-reels.txt"
: > "$list"
grep -v '^\s*#' "$FILM/parts.txt" | while read -r n look; do
  [ -n "${n:-}" ] || continue
  echo "$(date '+%F %T') part $n ($look): starting"
  .venv/bin/movie-director --config "$FILM/movie-director-$look.toml" run \
    --plan "$FILM/plan-part-$n.json" --run-id "$NAME-part-$n" --resume --seed "${SEED:-0}"
  echo "$(date '+%F %T') part $n: exit $?"
  reel="$MD_OUTPUT/runs/$NAME-part-$n/reel.mp4"
  [ -f "$reel" ] && echo "file '$reel'" >> "$list"
done
ffmpeg -nostdin -y -v error -f concat -safe 0 -i "$list" -c copy "$MD_OUTPUT/$NAME.mp4" \
  && echo "$(date '+%F %T') film: $MD_OUTPUT/$NAME.mp4" \
  || echo "$(date '+%F %T') joining the parts failed"
