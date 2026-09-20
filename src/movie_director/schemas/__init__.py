"""Pydantic data contracts for the pipeline.

These types are the project's stable surface. Stages and adapters are expected to be replaced as
the model landscape changes; these are not.
"""

from movie_director.schemas.assets import (
    AssetKind,
    CharacterAssets,
    ResolvedAsset,
    slugify,
)
from movie_director.schemas.caption_safety import (
    RULES,
    CaptionSafetyRule,
    CaptionSafetyViolation,
    assert_caption_safe,
    find_violations,
    format_violations,
)
from movie_director.schemas.constants import (
    DEFAULT_SHOT_DURATION_SECONDS,
    MAX_SHOT_DURATION_SECONDS,
    MIN_SHOT_DURATION_SECONDS,
)
from movie_director.schemas.evaluation import (
    CriterionScore,
    EvaluationCriterion,
    EvaluationReport,
)
from movie_director.schemas.scene import Scene
from movie_director.schemas.shot import (
    DialogueLine,
    Shot,
    SoundCue,
    describe_dialogue_leak,
    find_dialogue_leak,
)
from movie_director.schemas.take import RenderResult, Take

__all__ = [
    "DEFAULT_SHOT_DURATION_SECONDS",
    "MAX_SHOT_DURATION_SECONDS",
    "MIN_SHOT_DURATION_SECONDS",
    "RULES",
    "AssetKind",
    "CaptionSafetyRule",
    "CaptionSafetyViolation",
    "CharacterAssets",
    "CriterionScore",
    "DialogueLine",
    "EvaluationCriterion",
    "EvaluationReport",
    "RenderResult",
    "ResolvedAsset",
    "Scene",
    "Shot",
    "SoundCue",
    "Take",
    "assert_caption_safe",
    "describe_dialogue_leak",
    "find_dialogue_leak",
    "find_violations",
    "format_violations",
    "slugify",
]
