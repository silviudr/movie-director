# Plan: Phase 2 — Data Contracts

Five task groups. Group 2 is the one that matters; the rest exist to serve it.

---

## Group 1: Constants

1. `src/movie_director/schemas/constants.py`:
   - `DEFAULT_SHOT_DURATION_SECONDS: Final[float] = 12.0`
   - `MIN_SHOT_DURATION_SECONDS` / `MAX_SHOT_DURATION_SECONDS` bounds used by the `Shot` field
   - Module docstring stating this is the single source for the duration target and that Phase 4
     makes it configurable

---

## Group 2: Caption Safety

2. `src/movie_director/schemas/caption_safety.py` — a named-rule engine:
   - `CaptionSafetyRule` — frozen dataclass: `name`, `pattern`, `explanation`
   - `RULES: Final[tuple[CaptionSafetyRule, ...]]` covering at minimum:
     - `quoted-speech` — double or curly-quoted runs of three or more characters
     - `screen-text-directive` — subtitle, caption, text overlay, on-screen text, title card,
       intertitle, lower third, watermark, credits
     - `text-rendering-verb` — a surface (sign, banner, poster, screen, label, placard) combined
       with reads / reading / says / saying / spelling / written / inscribed / emblazoned
     - `speaker-attribution` — screenplay-style `NAME:` cue at the start of a line
   - `CaptionSafetyViolation` — frozen dataclass: `rule`, `matched_text`, `position`
   - `find_violations(text: str) -> list[CaptionSafetyViolation]`
   - `format_violations(violations) -> str` — a message naming each rule, quoting the offending
     span, and stating the remedy. This string is fed back to the Director model in Phase 6, so it
     must be instructive, not just diagnostic.
   - `assert_caption_safe(text: str, *, field: str) -> str` — raises `ValueError` with the formatted
     message; returns the text unchanged so it can be used directly as a Pydantic validator

3. Rules are case-insensitive and compiled once at import.

---

## Group 3: Core Models

4. `src/movie_director/schemas/shot.py`:
   - `DialogueLine` — `character: str`, `text: str` (both non-empty after strip)
   - `SoundCue` — `description: str`
   - `Shot` — `id`, `index`, `visual_prompt`, `dialogue`, `sound`, `characters`,
     `duration_seconds`
     - field validator applies `assert_caption_safe` to `visual_prompt`
     - **model validator** rejects a shot whose `visual_prompt` contains the normalised text of any
       of its own dialogue lines (case- and punctuation-insensitive, whitespace-collapsed)
     - model validator requires every `DialogueLine.character` to appear in `characters`

5. `src/movie_director/schemas/scene.py`:
   - `Scene` — `id`, `title`, `source_text`, `shots: list[Shot]`
   - validator: shot `index` values are unique and contiguous from 0
   - `total_duration_seconds` computed property

6. `src/movie_director/schemas/take.py`:
   - `Take` — `shot_id`, `attempt` (>= 1), `seed` (>= 0), `model_id`,
     `resolved_visual_prompt` (caption-checked), `negative_prompt` (**not** checked, by design —
     comment must say why), `asset_digests: Mapping[str, str]`, `created_at`
   - `RenderResult` — `take`, `video_path: Path`, `duration_seconds`, `has_audio: bool`

7. `src/movie_director/schemas/evaluation.py`:
   - `EvaluationCriterion(StrEnum)` — `CHARACTER_CONSISTENCY`, `WARDROBE_CONSISTENCY`,
     `LIGHTING_CONTINUITY`, `VISUAL_ARTIFACTS`, `BURNED_IN_TEXT`
   - `CriterionScore` — `criterion`, `score` (0.0–1.0), `comment`
   - `EvaluationReport` — `shot_id`, `attempt`, `scores`, `threshold`, `notes`;
     `passed` computed property (all scores >= threshold); `failed_criteria` property
   - validator: no duplicate criteria in `scores`

8. `src/movie_director/schemas/__init__.py` re-exports the public names with `__all__`.

---

## Group 4: Typing Configuration

9. If mypy `--strict` complains about Pydantic-generated signatures, enable
   `plugins = ["pydantic.mypy"]` in `[tool.mypy]`. This adds no runtime dependency — the plugin
   ships inside pydantic. Do not relax `strict`.

---

## Group 5: Tests

10. `tests/test_caption_safety.py`:
    - Parametrised: **every** rule has at least one string that trips it, asserted by rule name
    - Parametrised: clean noir prompts that must NOT trip any rule (false-positive guard) — include
      "a neon sign flickers above the door", "rain-slicked street", apostrophes like
      "the detective's office"
    - `format_violations` output names the rule and contains the offending span

11. `tests/test_shot.py`:
    - A valid shot round-trips through `model_dump_json` / `model_validate_json` unchanged
    - Each lexical violation category is rejected when placed in `visual_prompt`
    - **Dialogue leakage**: a shot whose `visual_prompt` embeds its own dialogue text is rejected,
      including when casing, punctuation, and internal whitespace differ
    - A dialogue line naming a character absent from `characters` is rejected
    - Frozen: mutating a field raises
    - `extra="forbid"`: an unknown field raises
    - Duration bounds enforced

12. `tests/test_scene.py` — contiguity and uniqueness of shot indices; `total_duration_seconds`.

13. `tests/test_take.py`:
    - `Take.resolved_visual_prompt` is caption-checked
    - **`Take.negative_prompt` accepts "no subtitles, no captions, no on-screen text"** — the
      regression test for the exemption decision
    - Provenance completeness: constructing a `Take` without seed / model id / digests fails

14. `tests/test_evaluation.py` — `passed` true and false cases, `failed_criteria`, duplicate
    criteria rejected, score bounds enforced.

15. All test functions annotated `-> None`; suite stays GPU-free and network-free.
