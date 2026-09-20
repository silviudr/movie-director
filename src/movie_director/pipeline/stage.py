"""The one interface every pipeline stage implements."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from movie_director.pipeline.context import ShotContext
from movie_director.pipeline.state import StageState

__all__ = ["Stage"]


@runtime_checkable
class Stage(Protocol):
    """A unit of per-shot work.

    Stages describe themselves and the runner reads that description, rather than the runner
    matching on stage names. Adding a stage therefore does not mean editing the runner.
    """

    name: str
    """Human-readable identity, used in transition records and error messages."""

    state: StageState
    """The state a shot occupies while this stage runs."""

    exclusive: bool
    """Whether this stage needs sole use of the machine.

    Set on any stage that loads the video model: there is one GPU, and two shots reaching it
    together would try to load those weights twice.
    """

    retry_entry: bool
    """Whether a retry re-enters the pipeline here.

    Exactly one stage in a pipeline sets this. A rejected take means an unlucky seed, so retries
    resume at generation rather than re-deriving the shot from the script.
    """

    async def run(self, ctx: ShotContext) -> ShotContext:
        """Do the work and return a new context carrying the result."""
        ...
