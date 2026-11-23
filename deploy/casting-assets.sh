#!/usr/bin/env bash
# Turn a casting clip into a reference asset.
#
#   deploy/casting-assets.sh face  <clip.mp4> <character-dir> [seconds]   tight crop of the head
#   deploy/casting-assets.sh voice <clip.mp4> <character-dir>             the spoken line as .wav
#   deploy/casting-assets.sh scene <clip.mp4> <scene-dir>     [seconds]   one full frame
#
# Files are named after the folder, e.g. characters/deea/deea-face.jpg, so the asset library finds
# them. The face crop assumes a centred head-and-shoulders portrait at 864x480 (H3's output): a
# 440x470 window from x=212. Pick [seconds] (default 3) where the face is settled and the mouth
# mostly closed. Tight face crops work best: full-length portraits and studio backdrops get copied
# into every shot.
set -eu
MODE="${1:?usage: casting-assets.sh face|voice|scene <clip> <dir> [seconds]}"
CLIP="${2:?missing clip}"
DIR="${3:?missing target dir}"
AT="${4:-3}"
mkdir -p "$DIR"
name=$(basename "$DIR")
case "$MODE" in
  face)  ffmpeg -nostdin -y -v error -ss "$AT" -i "$CLIP" -frames:v 1 -vf "crop=440:470:212:0" \
           -q:v 2 "$DIR/$name-face.jpg" && echo "$DIR/$name-face.jpg" ;;
  voice) ffmpeg -nostdin -y -v error -i "$CLIP" -vn -ac 1 -ar 44100 "$DIR/$name-voice.wav" \
           && echo "$DIR/$name-voice.wav" ;;
  scene) ffmpeg -nostdin -y -v error -ss "$AT" -i "$CLIP" -frames:v 1 -q:v 2 \
           "$DIR/$(basename "$CLIP" .mp4).jpg" && echo "$DIR/$(basename "$CLIP" .mp4).jpg" ;;
  *) echo "unknown mode $MODE (face, voice or scene)" >&2; exit 2 ;;
esac
