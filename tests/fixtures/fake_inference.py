#!/usr/bin/env python3
"""A stand-in for the user's inference script.

Real enough that the subprocess path is genuinely exercised: it is launched by an actual
interpreter, reads the job file it is handed, and writes a file where the job says to. Behaviour is
steered by directives hidden in the job's visual prompt, so tests can drive failure modes without a
second script.

Directives (anywhere in visual_prompt):
  __FAIL__     exit non-zero with a message on stderr
  __HANG__     sleep well past any test timeout
  __NOWRITE__  exit cleanly having written nothing
"""

import json
import sys
import time
from pathlib import Path


def main() -> int:
    job = json.loads(Path(sys.argv[1]).read_text())
    prompt = job["visual_prompt"]

    if "__FAIL__" in prompt:
        print("traceback: CUDA out of memory (simulated)", file=sys.stderr)
        return 3

    if "__HANG__" in prompt:
        time.sleep(30)

    if "__NOWRITE__" in prompt:
        return 0

    output = Path(job["output_path"])
    output.parent.mkdir(parents=True, exist_ok=True)
    # A recognisable stand-in for a clip, carrying the inputs back so tests can inspect them.
    output.write_text(
        json.dumps(
            {
                "fake_clip": True,
                "seed": job["seed"],
                "attempt": job["attempt"],
                "model_id": job["model_id"],
                "visual_prompt": prompt,
                "dialogue": job["dialogue"],
                "sound": job["sound"],
                "negative_prompt": job["negative_prompt"],
                "reference_images": job["reference_images"],
            }
        )
    )
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
