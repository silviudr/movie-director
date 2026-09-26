"""The async client every language and vision role shares.

Structured output goes over the OpenAI `response_format: json_schema` field rather than vLLM's own
`guided_json`, so the wire format stays portable -- Principle 5 asks that a server swap be a config
change, not a rewrite. The schema sent to the model is generated from the same Pydantic model the
reply is validated against, so the two cannot drift apart.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Annotated, Any, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from movie_director.adapters.errors import (
    SchemaValidationError,
    VllmRequestError,
    VllmResponseError,
)
from movie_director.adapters.messages import Message
from movie_director.config.settings import VllmRoleSettings

__all__ = ["HttpRetrySettings", "VllmClient"]

ModelT = TypeVar("ModelT", bound=BaseModel)

_RETRYABLE_STATUSES = frozenset({408, 429})


class HttpRetrySettings(BaseModel):
    """Bounded exponential backoff for transient failures only.

    Shot-level retries are Phase 3's job. This exists so a one-second network blip does not burn a
    whole render attempt.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_attempts: Annotated[int, Field(ge=1)] = 3
    initial_backoff_seconds: Annotated[float, Field(ge=0)] = 0.5
    backoff_multiplier: Annotated[float, Field(ge=1)] = 2.0
    max_backoff_seconds: Annotated[float, Field(ge=0)] = 8.0

    def delay_for(self, attempt: int) -> float:
        """Capped exponential backoff before the attempt following `attempt`."""
        raw = self.initial_backoff_seconds * (self.backoff_multiplier ** (attempt - 1))
        return min(raw, self.max_backoff_seconds)


def _is_retryable_status(status: int) -> bool:
    return status in _RETRYABLE_STATUSES or status >= 500


def _retry_after_seconds(response: httpx.Response, cap: float) -> float | None:
    """Honour `Retry-After` when the server sends a parseable one, capped by our ceiling."""
    raw = response.headers.get("retry-after")
    if raw is None:
        return None
    try:
        seconds = float(raw)
    except ValueError:
        return None
    return min(max(seconds, 0.0), cap)


class VllmClient:
    """One role's connection to an OpenAI-compatible endpoint."""

    def __init__(
        self,
        role_name: str,
        settings: VllmRoleSettings,
        *,
        client: httpx.AsyncClient | None = None,
        retry: HttpRetrySettings | None = None,
    ) -> None:
        self.role_name = role_name
        self.settings = settings
        self.retry = retry or HttpRetrySettings()
        self.base_url = str(settings.base_url).rstrip("/")
        # Ownership decides who closes: an injected client belongs to the caller, which is what
        # makes MockTransport injection clean and lets a real run share one connection pool.
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=settings.timeout_seconds)

    async def __aenter__(self) -> VllmClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying client, but only if this object created it."""
        if self._owns_client:
            await self._client.aclose()

    @property
    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.settings.api_key is not None:
            headers["Authorization"] = f"Bearer {self.settings.api_key.get_secret_value()}"
        return headers

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        """POST with bounded retries on transient failures.

        4xx other than 408 and 429 raise immediately: the same request will fail the same way.
        """
        url = f"{self.base_url}/chat/completions"
        last_status: int | None = None
        last_detail = ""

        for attempt in range(1, self.retry.max_attempts + 1):
            try:
                response = await self._client.post(
                    url,
                    json=payload,
                    headers=self._headers,
                    timeout=self.settings.timeout_seconds,
                )
            except httpx.TransportError as exc:
                last_status, last_detail = None, f"{type(exc).__name__}: {exc}"
            else:
                if response.status_code < 400:
                    return response
                last_status = response.status_code
                last_detail = response.text[:500]
                if not _is_retryable_status(response.status_code):
                    raise VllmRequestError(
                        self.role_name,
                        url,
                        attempt,
                        status_code=response.status_code,
                        detail=last_detail,
                    )
                override = _retry_after_seconds(response, self.retry.max_backoff_seconds)
                if attempt < self.retry.max_attempts:
                    delay = override if override is not None else self.retry.delay_for(attempt)
                    await asyncio.sleep(delay)
                continue

            if attempt < self.retry.max_attempts:
                await asyncio.sleep(self.retry.delay_for(attempt))

        raise VllmRequestError(
            self.role_name,
            url,
            self.retry.max_attempts,
            status_code=last_status,
            detail=last_detail,
        )

    def _content(self, response: httpx.Response) -> str:
        """Pull the assistant's text out, or explain what the reply was missing."""
        try:
            body = response.json()
        except ValueError as exc:
            raise VllmResponseError(self.role_name, f"body was not JSON: {exc}") from exc

        if not isinstance(body, dict):
            raise VllmResponseError(
                self.role_name, f"expected an object, got {type(body).__name__}"
            )
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices:
            raise VllmResponseError(self.role_name, "response contained no choices")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if not isinstance(message, dict):
            raise VllmResponseError(self.role_name, "first choice had no message object")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise VllmResponseError(self.role_name, "first choice had empty content")
        return content

    def _payload(self, messages: Sequence[Message], **options: object) -> dict[str, Any]:
        # Precedence: per-call options beat configured role options beat the defaults here.
        return {
            "model": self.settings.model_id,
            "messages": [m.to_payload() for m in messages],
            **self.settings.request_options,
            **options,
        }

    async def complete_text(self, messages: Sequence[Message], **options: object) -> str:
        """Return the assistant's reply as plain text."""
        return self._content(await self._post(self._payload(messages, **options)))

    async def complete_structured(
        self,
        messages: Sequence[Message],
        schema: type[ModelT],
        **options: object,
    ) -> ModelT:
        """Ask for, and validate, an instance of `schema`.

        Content that is not JSON, and JSON of the wrong shape, both surface as
        `SchemaValidationError` -- pydantic reports an unparseable body as a `json_invalid`
        validation error, so one branch covers both. Neither is retried here: the request has
        to change, and Phase 6 re-asks with `feedback`.
        """
        json_schema = schema.model_json_schema()
        payload = self._payload(
            messages,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": json_schema, "strict": True},
            },
            **options,
        )
        content = self._content(await self._post(payload))
        try:
            return schema.model_validate_json(content)
        except ValidationError as exc:
            raise SchemaValidationError(
                self.role_name,
                schema.__name__,
                content,
                _format_validation_feedback(schema.__name__, exc),
            ) from exc


def _format_validation_feedback(schema_name: str, error: ValidationError) -> str:
    """Describe a validation failure in terms a model can act on."""
    lines = [f"The reply did not satisfy the {schema_name} schema. Problems found:"]
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"]) or "(root)"
        lines.append(f"  - {location}: {item['msg']}")
    lines.append(
        "Return a single corrected JSON object matching the schema exactly -- no prose, no code "
        "fences, no fields outside the schema."
    )
    return "\n".join(lines)
