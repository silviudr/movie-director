#!/usr/bin/env python3
"""The generator script for MiniMax-H3 served by ComfyUI. Point `generator.script_path` here.

A thin wrapper so the Phase 8 subprocess contract ("run a script with a job file") is unchanged;
the logic lives in `movie_director.adapters.comfyui`, where it is typed and tested.
"""

from movie_director.adapters.comfyui import main

if __name__ == "__main__":
    raise SystemExit(main())
