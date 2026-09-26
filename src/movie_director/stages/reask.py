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
    check: Callable[[ModelT], str | None] | None = None,
) -> ModelT:
    """Ask for `schema`, correcting the model up to `max_reask_attempts` times.

    A rejected reply is re-sent with the model's own output echoed back plus the validation
    feedback, so it can see precisely what it got wrong. Transport failures are not caught here:
    a dead endpoint is not a misunderstanding.

    `check` inspects a reply that *did* validate and returns feedback if it is still unacceptable
    -- for problems no schema can express, such as content missing relative to the source. Its
    feedback is handled exactly like a schema rejection.
    """
    if max_reask_attempts < 0:
        msg = f"max_reask_attempts must be >= 0, got {max_reask_attempts}"
        raise ValueError(msg)

    conversation = list(messages)
    last_feedback = ""

    for attempt in range(1, max_reask_attempts + 2):
        try:
            reply = await client.complete_structured(conversation, schema)
        except SchemaValidationError as exc:
            last_feedback, raw = exc.feedback, exc.raw_content
            cause: Exception | None = exc
        else:
            problem = check(reply) if check is not None else None
            if problem is None:
                return reply
            last_feedback, raw, cause = problem, reply.model_dump_json(), None

        if attempt > max_reask_attempts:
            raise on_exhausted(attempt, last_feedback) from cause
        conversation = [
            *conversation,
            Message(role="assistant", content=raw),
            Message(role="user", content=build_reask(last_feedback)),
        ]

    raise on_exhausted(max_reask_attempts + 1, last_feedback)
