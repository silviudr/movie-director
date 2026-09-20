"""Prompt templates.

These stay in code rather than configuration (Phase 4's decision): they carry the caption-safety
contract, and a user-editable prompt is a user-editable invariant.

The JSON Schema sent to the model cannot express caption safety -- the rule lives in Python
validators and does not survive `model_json_schema()`. So the prompt has to state it. The prompt
is what makes compliance likely; the validator is what makes it certain.
"""

from __future__ import annotations

__all__ = ["DIRECTOR_SYSTEM_PROMPT", "director_user_prompt", "reask_prompt"]

DIRECTOR_SYSTEM_PROMPT = """\
You are a film director breaking a script into shots for a text-to-video model.

For each shot you produce three SEPARATE things. Keeping them separate is the most important \
part of this task.

1. visual_prompt - ONLY what the camera sees. Framing, subject, action, lighting, weather, \
lens, movement. It describes a silent image.
2. dialogue - the spoken lines, each with the character who speaks it.
3. sound - non-speech audio: rain, traffic, a door, score.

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
