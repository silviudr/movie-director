"""Single source of truth for shot-level constants.

The duration target lives here and nowhere else. Phase 4 introduces configuration loading and
will make it settable at runtime; until then every module imports the default from this file
rather than repeating the number.
"""

from typing import Final

DEFAULT_SHOT_DURATION_SECONDS: Final[float] = 12.0
"""Target length of a single renderable shot, in seconds."""

MIN_SHOT_DURATION_SECONDS: Final[float] = 1.0
"""Below this a shot is not worth a render pass."""

MAX_SHOT_DURATION_SECONDS: Final[float] = 60.0
"""Upper bound guarding against a model emitting an entire scene as one shot."""
