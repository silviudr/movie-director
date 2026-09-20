#!/usr/bin/env python3
"""A stand-in for ffprobe: prints a duration.

Reports 12.0 seconds normally. If the clip path contains `__BADDURATION__` it prints something
unparseable, and if it contains `__PROBEFAIL__` it exits non-zero.
"""

import sys


def main() -> int:
    clip = sys.argv[-1]
    if "__PROBEFAIL__" in clip:
        print("could not open input", file=sys.stderr)
        return 1
    if "__BADDURATION__" in clip:
        print("N/A")
        return 0
    print("12.000000")
    return 0


if __name__ == "__main__":
    sys.exit(main())
