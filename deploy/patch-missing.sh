#!/usr/bin/env bash
# Patch a finished, upscaled film: retry the shots that are still missing, upscale only the ones
# that now succeed, and splice them into the 1080p film at their exact place - without upscaling
# the whole film again (which takes a day). Then add the credits.
#
#   deploy/patch-missing.sh <film-dir> <name> <film-1080p.mp4> <output.mp4> [credits.txt]
#
# <film-dir> and <name> are as for film-parts.sh; <film-1080p.mp4> is the upscaled film WITHOUT
# credits. Fix the plans of the missing shots first if they need it. Needs the services running for
# the re-render; stops them for the upscale and starts them again at the end.
#
# Settings: MD_HOME ($HOME/movie-director), MD_OUTPUT ($HOME/md-output), SEED (7000).
set -u
FILM="${1:?usage: patch-missing.sh <film-dir> <name> <film-1080p.mp4> <output.mp4> [credits.txt]}"
NAME="${2:?missing name}"; SRC=$(realpath "${3:?missing film-1080p.mp4}"); OUT=$(realpath -m "${4:?missing output.mp4}")
CREDITS="${5:-}"
MD_HOME="${MD_HOME:-$HOME/movie-director}"; MD_OUTPUT="${MD_OUTPUT:-$HOME/md-output}"
W="$(dirname "$OUT")/patch-$NAME"; mkdir -p "$W"
log() { echo "$(date '+%F %T') $*"; }
parts=$(grep -v '^\s*#' "$FILM/parts.txt" | awk 'NF >= 2 {print $1}' | tr '\n' ' ')

python3 - "$MD_OUTPUT" "$NAME" "$parts" > "$W/missing.txt" <<'PY'
import json, sys
out, name, parts = sys.argv[1], sys.argv[2], sys.argv[3].split()
for n in parts:
    d = json.load(open(f"{out}/runs/{name}-part-{n}/run.json"))["shots"]
    print("\n".join(sid for sid, v in sorted(d.items()) if v["outcome"] == "failed"))
PY
sed -i '/^$/d' "$W/missing.txt"
[ -s "$W/missing.txt" ] || { log "nothing missing"; exit 0; }
log "missing: $(tr '\n' ' ' < "$W/missing.txt")"

SEED="${SEED:-7000}" "$MD_HOME/deploy/film-parts.sh" "$FILM" "$NAME"

# Where each rescued shot sits in the full timeline, from the normalised clips' durations.
python3 - "$MD_OUTPUT" "$NAME" "$parts" "$W" > "$W/rescued.txt" <<'PY'
import json, subprocess, sys
from pathlib import Path
out, name, parts, work = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(), Path(sys.argv[4])
missing = set(work.joinpath("missing.txt").read_text().split())
def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", str(p)]).strip())
offset = 0.0
for n in parts:
    run = out / "runs" / f"{name}-part-{n}"
    decisions = json.load(open(run / "run.json"))["shots"]
    for clip in sorted((run / "normalised").glob("*.mp4")):
        sid = clip.stem.split("-", 1)[1]
        if sid in missing and decisions[sid]["outcome"] != "failed":
            print(f"{sid} {offset:.3f} {clip}")
        offset += dur(clip)
PY
if [ ! -s "$W/rescued.txt" ]; then log "no missing shot was rescued; nothing to splice"; exit 0; fi
log "rescued: $(cut -d' ' -f1 "$W/rescued.txt" | tr '\n' ' ')"

"$MD_HOME/deploy/stop-services.sh"
while read -r sid _ clip; do
  "$MD_HOME/deploy/upscale.sh" "$clip" "$W/$sid-1080p.mp4" || { log "upscale of $sid failed"; exit 1; }
done < "$W/rescued.txt"

# Cut the film at each insertion point and join the pieces with the new shots, in one re-encode.
# Offsets are on the complete timeline; the film lacks every inserted shot, so each insertion point
# moves back by the length of the shots inserted before it.
python3 - "$SRC" "$W" "$OUT.nocredits.mp4" <<'PY'
import subprocess, sys
from pathlib import Path
src, work, dst = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
inserts = [line.split()[:2] for line in work.joinpath("rescued.txt").read_text().splitlines()]
inputs = ["-i", src] + sum((["-i", str(work / f"{sid}-1080p.mp4")] for sid, _ in inserts), [])
parts, filters, cursor, added = [], [], 0.0, 0.0
for k, (sid, at) in enumerate(inserts, start=1):
    cut = float(at) - added
    filters.append(f"[0:v]trim=start={cursor}:end={cut},setpts=PTS-STARTPTS[v{k}a];"
                   f"[0:a]atrim=start={cursor}:end={cut},asetpts=PTS-STARTPTS[a{k}a]")
    parts += [f"[v{k}a][a{k}a]", f"[{k}:v][{k}:a]"]
    cursor = cut
    added += float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                            "-of", "csv=p=0", str(work / f"{sid}-1080p.mp4")]))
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
