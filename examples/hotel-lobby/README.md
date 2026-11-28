# Example: a hotel lobby, one detective, one line

The smallest real project: a one-scene screenplay, a config, and the asset layout movie-director
expects. It renders a few shots of MARLOWE arriving at an empty hotel desk on a rainy night.

```
hotel-lobby/
  screenplay.txt                 the script - screenplay format: cues in capitals, dialogue below
  movie-director.toml            models, paths and pipeline settings for a real run
  assets/characters/marlowe/     add marlowe-face.jpg (and optionally marlowe-voice.wav)
  assets/scene/                  optional: one image of the location
```

**Before running**, add a reference image of Marlowe: a tight crop of a face, e.g.
`assets/characters/marlowe/marlowe-face.jpg`. If you have none, cast him with H3 first - see
"Filming a multi-part film" in the top-level README (`deploy/render-jobs.sh` and
`deploy/casting-assets.sh`). Use only faces you have the right to use; never a real person
without their consent.

Then, from this folder, with vLLM and ComfyUI running:

```bash
export MOVIE_DIRECTOR_H3_STEPS=10 MOVIE_DIRECTOR_H3_TURBO=0
movie-director --config movie-director.toml preflight
movie-director --config movie-director.toml plan --script screenplay.txt --json plan.json
movie-director --config movie-director.toml run --plan plan.json --run-id hotel-lobby-v1
```

The reel lands in `output/runs/hotel-lobby-v1/reel.mp4`.

To try the pipeline with no models at all, run the test suite: `tests/test_cli.py` drives the same
CLI end to end against stand-ins for every model and tool.
