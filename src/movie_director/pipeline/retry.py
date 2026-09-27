"""How many times a rejected shot is re-rendered, and with what seed."""

from __future__ import annotations

import hashlib
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field

from movie_director.schemas.evaluation import EvaluationCriterion

__all__ = ["RetryPolicy"]

_SEED_MODULUS: Final[int] = 2**31


class RetryPolicy(BaseModel):
    """Bounded attempts with deterministic reseeding.

    Determinism matters more than randomness here: Principle 4 requires that a rerun of attempt 3
    reproduce attempt 3. Seeds are derived from the base seed and the attempt number, so the whole
    sequence is recoverable from the base seed alone.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_attempts: Annotated[int, Field(ge=1)] = 3

    accept_best_floor: Annotated[float, Field(ge=0.0, le=1.0)] | None = None
    hard_criteria: frozenset[EvaluationCriterion] = frozenset({EvaluationCriterion.BURNED_IN_TEXT})
    """Criteria a take must pass on its own for best-of-N to rescue it. Visible text is the
    default: it is Principle 2, and a rendered caption is never an acceptable compromise."""
    """When set, a shot that is rejected on every attempt keeps its best take instead of failing --
    provided every criterion of that take scored at least this floor.

    Found in Phase 11: a calibrated evaluator is reliably conservative, so without this a usable
    shot could be rejected on every attempt and dropped from the film, the worst outcome
    available. An editor uses the best take; so does the pipeline. `None` keeps the original
    behaviour, where exhaustion always fails.
    """

    def should_retry(self, attempt: int) -> bool:
        """Whether a shot rejected on `attempt` gets another one."""
        return attempt < self.max_attempts

    def seed_for(self, base_seed: int, attempt: int) -> int:
        """The seed for `attempt`, derived stably from `base_seed`.

        Attempt 1 returns the base seed unchanged, so a first take is reproducible from the base
        alone without consulting this policy.
        """
        if attempt < 1:
            msg = f"attempt must be >= 1, got {attempt}"
            raise ValueError(msg)
        if attempt == 1:
            return base_seed
        digest = hashlib.sha256(f"{base_seed}:{attempt}".encode()).digest()
        return int.from_bytes(digest[:4], "big") % _SEED_MODULUS
