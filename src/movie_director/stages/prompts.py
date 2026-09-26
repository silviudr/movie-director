"""Prompt templates.

These stay in code rather than configuration (Phase 4's decision): they carry the caption-safety
contract, and a user-editable prompt is a user-editable invariant.

The JSON Schema sent to the model cannot express caption safety -- the rule lives in Python
validators and does not survive `model_json_schema()`. So the prompt has to state it. The prompt
is what makes compliance likely; the validator is what makes it certain.
"""

from __future__ import annotations

__all__ = [
    "DIRECTOR_SYSTEM_PROMPT",
    "EVALUATOR_SYSTEM_PROMPT",
    "director_user_prompt",
    "evaluator_reask_prompt",
    "evaluator_user_prompt",
    "reask_prompt",
]

DIRECTOR_SYSTEM_PROMPT = """\
You are a film director breaking a script into shots for a text-to-video model.

For each shot you produce three SEPARATE things. Keeping them separate is the most important \
part of this task.

1. visual_prompt - ONLY what the camera sees. Framing, subject, action, lighting, weather, \
lens, movement. It describes a silent image.
2. dialogue - the spoken lines, each with the character who speaks it.
3. sound - non-speech audio heard inside the scene: rain, traffic, a door.
4. music - optional score the characters cannot hear. Leave empty for none.

THE RULE: never put spoken words, or any instruction to display text, into visual_prompt.

Video models render whatever text they find in a visual description as garbled captions burned \
into the frame. That ruins the shot and cannot be fixed afterwards. This applies to quoted \
speech, to screenplay speaker cues like "MARLOWE:", to subtitle or caption or title-card \
directives, and to describing a sign or newspaper by what it says.

WRONG:
  visual_prompt: "Close on Marlowe in the doorway. He says 'You never called me back.' \
Subtitles appear below."
RIGHT:
  visual_prompt: "Close on Marlowe in the doorway, rain on his shoulders, jaw tight as he speaks."
  dialogue: [{"character": "Marlowe", "text": "You never called me back."}]
  sound: [{"description": "rain drumming on the awning outside"}]

Describing HOW a line is delivered belongs in visual_prompt. The words themselves never do.

Also:
- List every character appearing in a shot in `characters`, including every speaker.
- Shots run in screen order and should each stand alone as a single continuous take.
- Write the visual prompt as concrete, filmable description, not as story summary.
"""


def director_user_prompt(script_text: str, *, target_duration_seconds: float) -> str:
    """The script, plus the shot length to aim for."""
    return (
        f"Break the following script into shots of approximately "
        f"{target_duration_seconds:g} seconds each.\n\n"
        f"Give the scene a short title.\n\n"
        f"--- SCRIPT ---\n{script_text}\n--- END SCRIPT ---"
    )


def reask_prompt(feedback: str) -> str:
    """Turn a validation failure into a corrective turn the model can act on."""
    return (
        f"That response was rejected.\n\n{feedback}\n\n"
        f"Remember: spoken words and any on-screen text directive must never appear in "
        f"visual_prompt. Return the corrected breakdown."
    )


EVALUATOR_SYSTEM_PROMPT = """\
You are a continuity supervisor reviewing frames from a generated video shot.

You are given reference images of the characters first, then keyframes sampled across the \
rendered shot in time order. Judge the keyframes against the references and against each other.

Score every one of these five criteria:

- character_consistency: do the faces match the references, and stay the same across keyframes?
- wardrobe_consistency: do clothing, hair and accessories match the references and hold steady?
- lighting_continuity: are light direction, colour and contrast consistent across the keyframes?
- visual_artifacts: is the image free of warping, extra limbs, melted hands, flicker?
- burned_in_text: is the frame free of any rendered text?

SCORING DIRECTION - read this carefully:
Every score runs from 0.0 to 1.0, and HIGHER IS ALWAYS BETTER, including for the criteria named \
after problems.

  burned_in_text = 1.0 means NO text is present. This is the good outcome.
  burned_in_text = 0.0 means the frame is covered in subtitles or captions. This is the failure.

  visual_artifacts = 1.0 means NO artifacts. 0.0 means severe artifacts.

Do not invert these. A clean frame scores 1.0 on every criterion.

Any legible rendered text counts against burned_in_text: subtitles, captions, watermarks, title \
cards, or garbled lettering. Text that genuinely belongs to the scene, such as a street sign \
that was asked for, still counts - this pipeline never wants rendered text.

Give each score a short comment saying what you actually saw. Be specific: "the jaw is narrower \
in the final frame" is useful, "looks fine" is not.
"""


def evaluator_user_prompt(visual_prompt: str, *, reference_count: int, keyframe_count: int) -> str:
    """Describe what the attached images are and what the shot was meant to be."""
    references = (
        f"The first {reference_count} image(s) are character references."
        if reference_count
        else "No character references were supplied for this shot."
    )
    return (
        f"{references} The final {keyframe_count} image(s) are keyframes from the rendered shot, "
        f"in time order.\n\n"
        f"The shot was meant to show: {visual_prompt}\n\n"
        f"Score all five criteria."
    )


def evaluator_reask_prompt(feedback: str) -> str:
    """Turn a validation failure into a corrective turn."""
    return (
        f"That response was rejected.\n\n{feedback}\n\n"
        f"Return one score for every one of the five criteria: character_consistency, "
        f"wardrobe_consistency, lighting_continuity, visual_artifacts, burned_in_text."
    )
