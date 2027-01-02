#!/usr/bin/env bash
# Render an end-credits card from a text file and append it to a finished film.
#
#   deploy/add-credits.sh <film.mp4> <credits.txt> <output.mp4> [seconds]
#
# Credits are drawn by ffmpeg, not by the video model: H3 misspells long on-screen text, and
# credits must be exact. The card matches the film's size, frame rate and audio format, and is
# joined without re-encoding the film, so an upscaled picture is left untouched.
#
# credits.txt, one line per line of the card, centred:
#   ! text     a title (large)
#   - text     small print
#   text       a normal line
#   (blank)    a gap
#   # text     a comment, ignored
#
# Settings: CREDITS_FONT (a TrueType font file; default DejaVu Serif), CREDITS_FADE (1 second).
set -eu
FILM="${1:?usage: add-credits.sh <film.mp4> <credits.txt> <output.mp4> [seconds]}"
TEXT="${2:?missing credits.txt}"
OUT="${3:?missing output.mp4}"
SECONDS_ON="${4:-18}"
FONT="${CREDITS_FONT:-$(fc-match -f '%{file}' 'DejaVu Serif' 2>/dev/null || true)}"
FADE="${CREDITS_FADE:-1}"
[ -f "$FONT" ] || { echo "no font file found; set CREDITS_FONT" >&2; exit 2; }

IFS=, read -r W H RATE < <(ffprobe -v error -select_streams v:0 \
  -show_entries stream=width,height,r_frame_rate -of csv=p=0 "$FILM")
IFS=, read -r AR CH < <(ffprobe -v error -select_streams a:0 \
  -show_entries stream=sample_rate,channels -of csv=p=0 "$FILM")

work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
# Sizes scale with the frame height, so the card reads the same at 480p and 1080p.
title=$(( H * 6 / 100 )); normal=$(( H * 37 / 1000 )); small=$(( H * 26 / 1000 )); gap=$(( H * 3 / 100 ))

# First pass: the height of the whole block, so it can be centred vertically.
total=0; n=0
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    "#"*) continue ;;
    "") total=$(( total + gap )) ;;
    "!"*) total=$(( total + title * 15 / 10 )) ;;
    "-"*) total=$(( total + small * 15 / 10 )) ;;
    *) total=$(( total + normal * 15 / 10 )) ;;
  esac
done < "$TEXT"

# Second pass: one drawtext per line. Each line's words go through a file, so no character in the
# credits ever needs escaping for ffmpeg's filter syntax.
y=$(( (H - total) / 2 )); filters=""
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    "#"*) continue ;;
    "") y=$(( y + gap )); continue ;;
    "!"*) size=$title; words="${line#!}" ;;
    "-"*) size=$small; words="${line#-}" ;;
    *) size=$normal; words="$line" ;;
  esac
  n=$(( n + 1 ))
  words="${words# }"
  # ffmpeg 6.1's drawtext drops one character from the end of a line for every multi-byte
  # character in it ("© 2026" came out as "© 202" in Episode 2's credits). Pad with one space per
  # UTF-8 continuation byte, so the spaces are what it drops.
  pad=$(printf '%s' "$words" | LC_ALL=C tr -cd '\200-\277' | wc -c)
  printf '%s%*s' "$words" "$pad" '' > "$work/line$n.txt"
  filters="$filters,drawtext=fontfile='$FONT':textfile='$work/line$n.txt':fontsize=$size:fontcolor=white:x=(w-text_w)/2:y=$y"
  y=$(( y + size * 15 / 10 ))
done < "$TEXT"

fade_out=$(echo "$SECONDS_ON - $FADE" | bc)
ffmpeg -nostdin -y -v error -f lavfi -i "color=c=black:s=${W}x${H}:r=${RATE}:d=${SECONDS_ON}" \
  -f lavfi -i "anullsrc=r=${AR}:cl=$([ "$CH" = 1 ] && echo mono || echo stereo)" -t "$SECONDS_ON" \
  -vf "format=yuv420p${filters},fade=t=in:st=0:d=${FADE},fade=t=out:st=${fade_out}:d=${FADE}" \
  -c:v libx264 -preset slow -crf 16 -profile:v high -pix_fmt yuv420p \
  -c:a aac -b:a 320k -ar "$AR" -shortest "$work/credits.mp4"

printf "file '%s'\nfile '%s'\n" "$(realpath "$FILM")" "$work/credits.mp4" > "$work/list.txt"
ffmpeg -nostdin -y -v error -f concat -safe 0 -i "$work/list.txt" -c copy -movflags +faststart "$OUT"
echo "$OUT"
