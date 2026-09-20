"""How many times a rejected shot is re-rendered, and with what seed."""

from __future__ import annotations

import hashlib
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field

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
