"""The interface stages depend on, so no stage imports a concrete client."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

from movie_director.adapters.messages import Message

__all__ = ["ChatClient"]

ModelT = TypeVar("ModelT", bound=BaseModel)


@runtime_checkable
class ChatClient(Protocol):
    """A chat endpoint that can be asked for a validated object."""

    async def complete_structured(
        self,
        messages: Sequence[Message],
        schema: type[ModelT],
        **options: object,
    ) -> ModelT:
        """Return an instance of `schema`, or raise `SchemaValidationError` describing why not."""
        ...

    async def complete_text(self, messages: Sequence[Message], **options: object) -> str:
        """Return the assistant's reply as plain text."""
        ...
