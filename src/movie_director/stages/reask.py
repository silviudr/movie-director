"""Asking a model again when its reply did not validate.

Extracted from the Director in Phase 9, when the Evaluator needed the same behaviour. A vision
model that omits one criterion should be corrected rather than failing the shot, exactly as a
director that leaks dialogue should be.

Distinct from the other two retry layers, and deliberately so:

* HTTP retries (Phase 5) resend an unchanged request because the network blipped.
* This resends a *changed* conversation because the model misread the brief.
* Shot retries (Phase 3) reseed a render because the sampling was unlucky.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from pydantic import BaseModel

from movie_director.adapters.errors import SchemaValidationError
from movie_director.adapters.messages import Message
from movie_director.adapters.protocols import ChatClient

__all__ = ["ask_with_reask"]


async def ask_with_reask[ModelT: BaseModel](
    client: ChatClient,
    messages: Sequence[Message],
    schema: type[ModelT],
    *,
    max_reask_attempts: int,
    build_reask: Callable[[str], str],
    on_exhausted: Callable[[int, str], Exception],
) -> ModelT:
    """Ask for `schema`, correcting the model up to `max_reask_attempts` times.

    A rejected reply is re-sent with the model's own output echoed back plus the validation
    feedback, so it can see precisely what it got wrong. Transport failures are not caught here:
    a dead endpoint is not a misunderstanding.
    """
    if max_reask_attempts < 0:
        msg = f"max_reask_attempts must be >= 0, got {max_reask_attempts}"
        raise ValueError(msg)

    conversation = list(messages)
    last_feedback = ""

    for attempt in range(1, max_reask_attempts + 2):
        try:
            return await client.complete_structured(conversation, schema)
        except SchemaValidationError as exc:
            last_feedback = exc.feedback
            if attempt > max_reask_attempts:
                raise on_exhausted(attempt, last_feedback) from exc
            conversation = [
                *conversation,
                Message(role="assistant", content=exc.raw_content),
                Message(role="user", content=build_reask(exc.feedback)),
            ]

    raise on_exhausted(max_reask_attempts + 1, last_feedback)
