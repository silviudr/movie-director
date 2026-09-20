#!/usr/bin/env python3
"""A stand-in for ffmpeg, so tests exercise the real subprocess path without needing ffmpeg.

Understands just enough of the invocation the adapter makes: `-ss <t> -i <clip> ... <output>`.
Writes a small PNG-like file at the output path and records the timestamp inside it, so tests can
assert where frames were sampled from.

If the clip path contains `__FFFAIL__`, exits non-zero instead.
"""

import sys
from pathlib import Path


def main() -> int:
    argv = sys.argv[1:]
    timestamp = argv[argv.index("-ss") + 1] if "-ss" in argv else "0"
    clip = argv[argv.index("-i") + 1] if "-i" in argv else ""
    output = Path(argv[-1])

    if "__FFFAIL__" in clip:
        print("Invalid data found when processing input", file=sys.stderr)
        return 1

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"\x89PNG\r\n\x1a\n" + f"t={timestamp}".encode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
