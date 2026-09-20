# Mission

**movie-director** is a local-first, autonomous video generation pipeline: raw script text in,
a finished, audio-synchronised reel out — produced entirely on your own hardware.

## Purpose

The **pipeline is the product.** Films are how we prove it works, not what we ship.

Every design decision is judged by one question: *does this make the pipeline more reliable,
more inspectable, and easier for someone else to run?* A visually stunning render that came out
of an unreproducible prompt is a failure. A mediocre render with a recorded seed, model id, and
prompt hash is a success we can iterate on.

The reference workload is a **vintage noir short film**, chosen because it stresses exactly the
things that break generative video pipelines: consistent character faces and wardrobe across
shots, continuity of lighting and shadow, and spoken dialogue that must stay *out of the frame*
as burned-in text.

## Primary Audience

**Other developers, running this on their own machines.** This is open-source software, not a
personal script. That imposes hard constraints:

- No paths, model names, or hostnames hardcoded to one machine — everything is configuration.
- A stranger must be able to clone, install, and get a mocked end-to-end run green **without a GPU**.
- Failures must say what broke, at which stage, for which shot — not raise a bare traceback from
  inside an HTTP client.
- The code is worth reading. Prefer the obvious construction over the clever one.

## Core Principles

### 1. Human tokens are gold; model tokens are cheap
Define strict, testable data contracts *before* writing generation code. Hours spent pinning a
schema save days of debugging agent loops that fail three stages downstream.

### 2. Caption safety is a data-contract invariant, not a prompt trick
Video models hallucinate garbled on-screen subtitles when dialogue is mixed into a visual scene
description. The schema therefore **structurally forbids** it: visual prompt strings, spoken
dialogue, and sound clauses are separate, validated fields that are only ever composed at the
adapter boundary. This is enforced by Pydantic validators and covered by tests. It is not a
convention anyone is trusted to remember.

### 3. Prove the state machine before spending GPU time
The full pipeline — every stage transition, retry path, and failure mode — must pass against
mocked vLLM and H3 payloads before any real weights are loaded. Debugging orchestration logic at
40 GB of resident VRAM is the most expensive way to find a typo.

### 4. Every artefact is reproducible
A rendered take records the seed, model identifier, resolved prompt, and its input asset digests.
If a shot can't be regenerated from what we stored, we didn't store enough.

### 5. Stages are replaceable; contracts are not
The Director, Asset Manager, Generator, Evaluator, and Post-Production stages each talk to the
pipeline through a narrow interface. The model landscape will churn — today's generator will be
obsolete within the year. The Shot schema should outlive all of them.

## What Success Looks Like

A developer clones the repo, runs the test suite with no GPU present, and watches a complete
five-stage pipeline execute against mocked models — including a deliberately failed continuity
check that triggers a reseeded retry. They then point a config file at their own vLLM endpoint,
drop in a script, and get back a stitched, loudness-normalised reel with no subtitles burned into
a single frame.
