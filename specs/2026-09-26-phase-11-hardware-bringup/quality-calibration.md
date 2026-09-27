# Phase 11 follow-up: output quality calibration (2026-09-26)

The first real run worked end to end but looked worse than its scores. This follow-up fixed what it
could and measured the rest. Every claim below comes from a run on the GX10 or from the calibration
set in `tests/gpu/calibration/`.

## Results

| Problem | Root cause | Fix | Evidence |
|---|---|---|---|
| **Identity drift** — a different man in shot 001 | Not image resolution. The Director listed only *speakers* in `characters`, so shots where Marlowe appears silently had **zero** references bound and H3 invented a face | `DraftShot.visible_characters`: any cast member the visual prompt names is bound. Cast comes from the screenplay | Every Marlowe shot now gets references; accepted shots match the reference |
| **Style drift** — letterbox and grade varying per shot | Nothing asked for a consistent look | Scene-level `style`, decided before the shots and leading every H3 prompt | All five reel shots share letterbox and grade |
| **Lenient evaluator** — bad takes passing | Not told who should appear; scored before observing | Named references, `observations` before `scores`, never identify real people, artefact = loss of *structure* not deliberate softness | No broken take passed on its own merits in the final run |
| **Then: over-strict evaluator** — good shots dropped | Mandatory score caps pulled every take to the cap value | Caps replaced by a severity scale; median of three judgements | Good-take medians 0.80 / 0.40 vs bad 0.00-0.30 |
| **Usable shots dropped** when every take is rejected | Exhaustion always failed | `RetryPolicy.accept_best_floor`: keep the best take above a floor, never one failing a hard criterion (visible text) | Final run: shot 002 rescued, shot 004 (genuinely broken) dropped |
| **Rescued shots invisible afterwards** | Decision held only in memory | `run.json` per run; `inspect` shows it | — |

Final run: 6 shots, 5 in the reel (33 s), 23.5 min. Shot 004 asked for a hand placing a hat on a
desk; all three takes were genuinely broken. Hands interacting with objects repeatedly defeat
4-step H3.

## How the evaluator was measured

Five, then eight, real takes with a human verdict each. What mattered most:

1. **One run per case is not a measurement.** The same take scored 0.2, 1.0 and 0.8 on successive
   runs; a lit sign passed at 1.0 once and failed three times after.
2. **Two models failed the same way**, so the method was at fault. Qwen3.6 and Gemma-4 both
   clustered at the rubric's cap values. Gemma was steadier but no more discriminating, and several
   times slower — Qwen3.6 stays the evaluator.
3. **Rubric caps flatten.** Every take has *something* a model can point to — rain on glass, a soft
   mouth mid-word — so "at most 0.3 if X" drags good and bad takes to the same number.
4. **My own labels needed correcting twice.** Shot 000 was labelled "Marlowe missing"; its prompt
   said nobody was visible yet. The calibration set records the corrected verdicts.

## Calibrated settings (GX10)

`evaluation_threshold = 0.65`, `evaluation_samples = 3`, `accept_best_floor = 0.35`,
`max_attempts = 3`. Chosen on eight cases with thin margins (0.30 vs floor 0.35 vs 0.40). They are a
starting point: grow the calibration set with every real run.

## Known limitations, carried forward

- **Unscripted extra people are not penalised.** Rescued shot 002 shows a second man at the desk;
  character consistency scored 1.0. Added to the calibration set as a failing case.
- **An unreadable lit sign goes both ways.** Borderline by nature.
- **The calibration test is marked `xfail`** until both are fixed — it states the bar the evaluator
  does not yet meet, rather than lowering the bar.
- **Hands meeting objects** are a generation limit at 4 steps. Worth testing more steps, or having
  the Director avoid such close-ups.
