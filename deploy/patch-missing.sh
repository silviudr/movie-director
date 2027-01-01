#!/usr/bin/env bash
# Patch a finished, upscaled film without upscaling all of it again (which takes a day): render
# the shots that are still missing, and optionally reshoot shots that were accepted but turned out
# wrong when watched; upscale only those, and splice them into the 1080p film at their exact place.
# Then add the credits.
#
#   deploy/patch-missing.sh <film-dir> <name> <film-1080p.mp4> <output.mp4> [credits.txt]
#   RESHOOT="3:7 9:3" deploy/patch-missing.sh ...     # also reshoot part 3 shot 7, part 9 shot 3
#
# <film-dir> and <name> are as for film-parts.sh; <film-1080p.mp4> is the upscaled film WITHOUT
# credits, built from the runs' current shots. Fix the plans first (plan-part-N.json).
# A reshot shot's old take is archived (archive-shots.sh) and put back if no new take passes.
# Needs the services running for the re-render; stops them for the upscale and starts them again.
#
# Settings: MD_HOME ($HOME/movie-director), MD_OUTPUT ($HOME/md-output), SEED (7000), RESHOOT ("").
set -u
FILM="${1:?usage: patch-missing.sh <film-dir> <name> <film-1080p.mp4> <output.mp4> [credits.txt]}"
NAME="${2:?missing name}"; SRC=$(realpath "${3:?missing film-1080p.mp4}"); OUT=$(realpath -m "${4:?missing output.mp4}")
CREDITS="${5:-}"
MD_HOME="${MD_HOME:-$HOME/movie-director}"; MD_OUTPUT="${MD_OUTPUT:-$HOME/md-output}"
W="$(dirname "$OUT")/patch-$NAME"; mkdir -p "$W"
log() { echo "$(date '+%F %T') $*"; }
parts=$(grep -v '^\s*#' "$FILM/parts.txt" | awk 'NF >= 2 {print $1}' | tr '\n' ' ')

# The film as it is now: each shot in it, where it starts and how long it is. Taken before any
# shot is archived, so it matches <film-1080p.mp4>.
python3 - "$MD_OUTPUT" "$NAME" "$parts" > "$W/before.txt" <<'PY'
import subprocess, sys
from pathlib import Path
out, name, parts = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split()
offset = 0.0
for n in parts:
    for clip in sorted((out / "runs" / f"{name}-part-{n}" / "normalised").glob("*.mp4")):
        length = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                       "format=duration", "-of", "csv=p=0", str(clip)]))
        print(f"{clip.stem.split('-', 1)[1]} {offset:.3f} {length:.3f}")
        offset += length
PY
log "film: $(ffprobe -v error -show_entries format=duration -of csv=p=0 "$SRC") s;" \
    "its shots add up to $(awk '{e=$2+$3} END {print e}' "$W/before.txt") s"

outcome() {  # <shot-id>: its outcome in its part's run.json
  python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["shots"].get(sys.argv[2], {}).get("outcome", "none"))' \
    "$MD_OUTPUT/runs/${1%-shot-*}/run.json" "$1"
}
python3 - "$MD_OUTPUT" "$NAME" "$parts" > "$W/missing.txt" <<'PY'
import json, sys
out, name, parts = sys.argv[1], sys.argv[2], sys.argv[3].split()
for n in parts:
    d = json.load(open(f"{out}/runs/{name}-part-{n}/run.json"))["shots"]
    print("\n".join(sid for sid, v in sorted(d.items()) if v["outcome"] == "failed"))
PY
sed -i '/^$/d' "$W/missing.txt"
: > "$W/reshoot.txt"; : > "$W/restored.txt"
for ps in ${RESHOOT:-}; do
  part="${ps%%:*}"; shot="${ps##*:}"; sid=$(printf '%s-part-%s-shot-%03d' "$NAME" "$part" "$shot")
  grep -q "^$sid " "$W/before.txt" || { log "cannot reshoot $sid: it is not in the film"; exit 1; }
  archive=$("$MD_HOME/deploy/archive-shots.sh" "$NAME-part-$part" "$shot" | sed -n 's/^archive: //p')
  echo "$sid $archive" >> "$W/reshoot.txt"
done
if [ ! -s "$W/missing.txt" ] && [ ! -s "$W/reshoot.txt" ]; then log "nothing to do"; exit 0; fi
log "missing: $(tr '\n' ' ' < "$W/missing.txt")"
log "reshoot: $(cut -d' ' -f1 "$W/reshoot.txt" | tr '\n' ' ')"

SEED="${SEED:-7000}" "$MD_HOME/deploy/film-parts.sh" "$FILM" "$NAME"

# A reshoot with no passing take gets its old take back; the film already has it.
while read -r sid archive; do
  if [ "$(outcome "$sid")" = failed ] && [ -d "$archive/$sid" ]; then
    shots="$MD_OUTPUT/runs/${sid%-shot-*}/shots"
    rm -rf "${shots:?}/$sid"; mv "$archive/$sid" "$shots/"; echo "$sid" >> "$W/restored.txt"
    log "no new take passed for $sid; put the old one back"
  fi
done < "$W/reshoot.txt"

# The edits, on the film's timeline: where each new shot goes, how much of the film it replaces
# (0 for a missing shot, the old take for a reshoot), and its clip.
python3 - "$MD_OUTPUT" "$NAME" "$parts" "$W" > "$W/edits.txt" <<'PY'
import json, re, sys
from pathlib import Path
out, name, parts, work = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(), Path(sys.argv[4])
def key(sid):
    part, shot = re.search(r"-part-(\w+)-shot-(\d+)$", sid).groups()
    return parts.index(part), int(shot)
before = {}
for line in work.joinpath("before.txt").read_text().splitlines():
    sid, at, length = line.split()
    before[sid] = (float(at), float(length))
reshoot = {line.split()[0] for line in work.joinpath("reshoot.txt").read_text().splitlines()}
restored = set(work.joinpath("restored.txt").read_text().split())
for sid in sorted((set(work.joinpath("missing.txt").read_text().split()) | reshoot) - restored, key=key):
    run = out / "runs" / sid.rsplit("-shot-", 1)[0]
    if json.load(open(run / "run.json"))["shots"].get(sid, {}).get("outcome") == "failed":
        continue
    clip = next((run / "normalised").glob(f"*-{sid}.mp4"))
    if sid in reshoot:
        at, cut = before[sid]
    else:
        at, cut = sum(length for s, (_, length) in before.items() if key(s) < key(sid)), 0.0
    print(f"{sid} {at:.3f} {cut:.3f} {clip}")
PY
if [ ! -s "$W/edits.txt" ]; then log "no shot was rescued or reshot; nothing to splice"; exit 0; fi
log "splicing: $(cut -d' ' -f1 "$W/edits.txt" | tr '\n' ' ')"

"$MD_HOME/deploy/stop-services.sh"
while read -r sid _ _ clip; do
  "$MD_HOME/deploy/upscale.sh" "$clip" "$W/$sid-1080p.mp4" || { log "upscale of $sid failed"; exit 1; }
done < "$W/edits.txt"

# Cut the film around each edit and join the pieces with the new shots, in one re-encode.
python3 - "$SRC" "$W" "$OUT.nocredits.mp4" <<'PY'
import subprocess, sys
from pathlib import Path
src, work, dst = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
edits = [line.split()[:3] for line in work.joinpath("edits.txt").read_text().splitlines()]
inputs = ["-i", src] + sum((["-i", str(work / f"{sid}-1080p.mp4")] for sid, _, _ in edits), [])
parts, filters, cursor = [], [], 0.0
for k, (sid, at, cut) in enumerate(edits, start=1):
    filters.append(f"[0:v]trim=start={cursor}:end={at},setpts=PTS-STARTPTS[v{k}a];"
                   f"[0:a]atrim=start={cursor}:end={at},asetpts=PTS-STARTPTS[a{k}a]")
    parts += [f"[v{k}a][a{k}a]", f"[{k}:v][{k}:a]"]
    cursor = float(at) + float(cut)
filters.append(f"[0:v]trim=start={cursor},setpts=PTS-STARTPTS[vz];"
               f"[0:a]atrim=start={cursor},asetpts=PTS-STARTPTS[az]")
parts.append("[vz][az]")
graph = ";".join(filters) + ";" + "".join(parts) + f"concat=n={len(parts)}:v=1:a=1[v][a]"
subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *inputs, "-filter_complex", graph,
                "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow", "-crf", "16",
                "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", "24", "-c:a", "aac", "-b:a", "320k",
                "-ar", "48000", "-movflags", "+faststart", dst], check=True)
PY
if [ -n "$CREDITS" ]; then
  "$MD_HOME/deploy/add-credits.sh" "$OUT.nocredits.mp4" "$CREDITS" "$OUT"
else
  mv "$OUT.nocredits.mp4" "$OUT"
fi
"$MD_HOME/deploy/restart-services.sh"
log "patched: $OUT"
