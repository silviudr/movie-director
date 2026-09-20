#!/usr/bin/env python3
"""A stand-in for ffmpeg, so tests exercise the real subprocess path without needing ffmpeg.

Understands the four invocations the adapter makes:

* keyframe extraction  -ss <t> -i <clip> -frames:v 1 <out>
* loudness measurement -i <clip> -af loudnorm=print_format=json -f null -
* loudness correction   -i <clip> -af loudnorm=...measured_I=... <out>
* concatenation         -f concat -safe 0 -i <list> [-c copy] <out>

Directives, matched against the input path:
  __FFFAIL__       fail any invocation
  __CONCATFAIL__   fail only the stream-copy concat, so the re-encode fallback is exercised
"""

import json
import sys
from pathlib import Path

MEASUREMENT = {
    "input_i": "-19.65",
    "input_tp": "-2.30",
    "input_lra": "5.40",
    "input_thresh": "-30.12",
    "output_i": "-16.02",
    "target_offset": "0.31",
}


def main() -> int:
    argv = sys.argv[1:]
    inputs = [argv[i + 1] for i, a in enumerate(argv) if a == "-i"]
    clip = inputs[0] if inputs else ""
    filters = argv[argv.index("-af") + 1] if "-af" in argv else ""

    if "__FFFAIL__" in clip:
        print("Invalid data found when processing input", file=sys.stderr)
        return 1

    # Measurement pass: ffmpeg prints the JSON object on stderr after its banner.
    if "print_format=json" in filters:
        print("ffmpeg version 0.0-fake\n  configuration: --enable-nothing", file=sys.stderr)
        print("[Parsed_loudnorm_0 @ 0x0]", file=sys.stderr)
        print(json.dumps(MEASUREMENT, indent=2), file=sys.stderr)
        return 0

    output = Path(argv[-1])

    # Concatenation: the input is a list file naming the clips.
    if "concat" in argv:
        if "-c" in argv and "__CONCATFAIL__" in Path(clip).read_text():
            print("Could not write header (incorrect codec parameters?)", file=sys.stderr)
            return 1
        parts = []
        for line in Path(clip).read_text().splitlines():
            if line.startswith("file '"):
                parts.append(Path(line[len("file '") : -1]).read_bytes())
        output.parent.mkdir(parents=True, exist_ok=True)
        mode = b"copy" if "-c" in argv else b"reencode"
        output.write_bytes(b"REEL:" + mode + b":" + b"|".join(parts))
        return 0

    output.parent.mkdir(parents=True, exist_ok=True)

    # Loudness correction: carry the clip through, recording that it was normalised.
    if "loudnorm" in filters:
        output.write_bytes(b"NORM:" + Path(clip).read_bytes())
        return 0

    # Keyframe extraction.
    timestamp = argv[argv.index("-ss") + 1] if "-ss" in argv else "0"
    output.write_bytes(b"\x89PNG\r\n\x1a\n" + f"t={timestamp}".encode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
