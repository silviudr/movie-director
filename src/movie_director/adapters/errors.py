"""Adapter faults, distinguished by what the caller should do about them.

The split matters more than it looks: a `VllmRequestError` means try again later, while a
`SchemaValidationError` means ask differently. Phase 6's re-ask loop branches on exactly
this, which is why the schema error carries feedback rather than only a description.
"""

from __future__ import annotations

from movie_director.pipeline.errors import PipelineError

__all__ = [
    "AdapterError",
    "SchemaValidationError",
    "VllmRequestError",
    "VllmResponseError",
]


class AdapterError(PipelineError):
    """Base class for every adapter fault."""


class VllmRequestError(AdapterError):
    """The endpoint could not be reached, or kept failing, after every permitted attempt."""

    def __init__(
        self,
        role: str,
        url: str,
        attempts: int,
        *,
        status_code: int | None = None,
        detail: str = "",
    ) -> None:
        self.role = role
        self.url = url
        self.attempts = attempts
        self.status_code = status_code
        status = f" (HTTP {status_code})" if status_code is not None else ""
        suffix = f": {detail}" if detail else ""
        super().__init__(
            f"vLLM role {role!r} at {url} failed after {attempts} attempt(s){status}{suffix}"
        )


class VllmResponseError(AdapterError):
    """The reply was not a usable chat completion at all."""

    def __init__(self, role: str, detail: str) -> None:
        self.role = role
        super().__init__(f"vLLM role {role!r} returned an unusable response: {detail}")


class SchemaValidationError(AdapterError):
    """The model answered, but not with what was asked for.

    Deliberately not named after any one server: this is part of the `ChatClient` contract, and
    stages branch on it. A Director that caught a vLLM-specific class would be coupled to vLLM
    through its error handling, which is the coupling Principle 5 exists to prevent. The transport
    errors above stay vLLM-flavoured because only the vLLM client raises them and nothing branches
    on them.

    Retrying this unchanged would waste tokens: the request needs to change. `feedback` is written
    to be handed straight back to the model.
    """

    def __init__(self, role: str, schema_name: str, raw_content: str, feedback: str) -> None:
        self.role = role
        self.schema_name = schema_name
        self.raw_content = raw_content
        self.feedback = feedback
        super().__init__(
            f"vLLM role {role!r} returned content that does not satisfy {schema_name}: {feedback}"
        )
