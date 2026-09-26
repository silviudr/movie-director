"""The vLLM client, driven through a fake transport.

Every test here exercises the real client -- request construction, retry behaviour, error mapping
and parsing. A stub client would have tested only itself.
"""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, SecretStr

from movie_director.adapters import (
    HttpRetrySettings,
    ImageContent,
    Message,
    SchemaValidationError,
    VllmClient,
    VllmRequestError,
    VllmResponseError,
)
from movie_director.config import VllmRoleSettings
from tests.fixtures import load_fixture

Handler = Callable[[httpx.Request], httpx.Response]

# Backoff is zero throughout: retry paths run at full speed and no test ever sleeps.
NO_WAIT = HttpRetrySettings(max_attempts=3, initial_backoff_seconds=0.0, max_backoff_seconds=0.0)


class Breakdown(BaseModel):
    title: str
    shot_count: int


def _client(
    handler: Handler, *, api_key: str | None = None, retry: HttpRetrySettings = NO_WAIT
) -> VllmClient:
    settings = VllmRoleSettings(
        model_id="test-model", api_key=SecretStr(api_key) if api_key else None
    )
    transport = httpx.MockTransport(handler)
    return VllmClient(
        "director", settings, client=httpx.AsyncClient(transport=transport), retry=retry
    )


def _responder(fixture: str, status: int = 200) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=load_fixture(fixture))

    return handler


def _recording(
    fixture: str = "vllm/structured_success.json",
) -> tuple[Handler, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=load_fixture(fixture))

    return handler, seen


async def _ask(client: VllmClient) -> Breakdown:
    return await client.complete_structured(
        [Message(role="user", content="break it down")], Breakdown
    )


@pytest.mark.asyncio
async def test_success_returns_a_validated_model_not_a_dict() -> None:
    result = await _ask(_client(_responder("vllm/structured_success.json")))
    assert isinstance(result, Breakdown)
    assert result.title == "Cold Open"
    assert result.shot_count == 3


@pytest.mark.asyncio
async def test_request_carries_the_model_and_the_messages() -> None:
    handler, seen = _recording()
    await _ask(_client(handler))
    body: dict[str, Any] = json.loads(seen[0].content)
    assert body["model"] == "test-model"
    assert body["messages"] == [{"role": "user", "content": "break it down"}]


@pytest.mark.asyncio
async def test_requested_schema_is_the_schema_we_validate_against() -> None:
    """The contract asked for and the contract enforced must be the same object."""
    handler, seen = _recording()
    await _ask(_client(handler))
    body = json.loads(seen[0].content)
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["name"] == "Breakdown"
    assert body["response_format"]["json_schema"]["schema"] == Breakdown.model_json_schema()


@pytest.mark.asyncio
async def test_api_key_becomes_a_bearer_header() -> None:
    handler, seen = _recording()
    await _ask(_client(handler, api_key="hunter2"))
    assert seen[0].headers["authorization"] == "Bearer hunter2"


@pytest.mark.asyncio
async def test_no_authorization_header_without_a_key() -> None:
    handler, seen = _recording()
    await _ask(_client(handler))
    assert "authorization" not in seen[0].headers


@pytest.mark.asyncio
async def test_content_that_is_not_json_raises_a_schema_error_with_feedback() -> None:
    with pytest.raises(SchemaValidationError) as excinfo:
        await _ask(_client(_responder("vllm/content_not_json.json")))
    assert excinfo.value.feedback
    assert "JSON" in excinfo.value.feedback
    assert excinfo.value.raw_content.startswith("Sure!")


@pytest.mark.asyncio
async def test_schema_violation_feedback_names_the_offending_field() -> None:
    with pytest.raises(SchemaValidationError) as excinfo:
        await _ask(_client(_responder("vllm/content_violates_schema.json")))
    assert "shot_count" in excinfo.value.feedback
    assert excinfo.value.schema_name == "Breakdown"


@pytest.mark.asyncio
async def test_empty_choices_raises_a_response_error() -> None:
    with pytest.raises(VllmResponseError, match="no choices"):
        await _ask(_client(_responder("vllm/no_choices.json")))


@pytest.mark.asyncio
async def test_body_that_is_not_json_raises_a_response_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>gateway</html>")

    with pytest.raises(VllmResponseError, match="not JSON"):
        await _ask(_client(handler))


@pytest.mark.asyncio
async def test_transient_500_is_retried_then_succeeds() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(500, text="overloaded")
        return httpx.Response(200, json=load_fixture("vllm/structured_success.json"))

    assert (await _ask(_client(handler))).shot_count == 3
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_persistent_500_fails_after_exactly_max_attempts() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(500, text="still overloaded")

    with pytest.raises(VllmRequestError) as excinfo:
        await _ask(_client(handler))
    assert len(calls) == 3
    assert excinfo.value.attempts == 3
    assert excinfo.value.status_code == 500
    assert "director" in str(excinfo.value)


@pytest.mark.asyncio
async def test_429_is_retried() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "0"}, text="slow down")
        return httpx.Response(200, json=load_fixture("vllm/structured_success.json"))

    await _ask(_client(handler))
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_400_raises_immediately_without_retrying() -> None:
    """The same malformed request will fail the same way; retrying is pure waste."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(400, text="bad request")

    with pytest.raises(VllmRequestError) as excinfo:
        await _ask(_client(handler))
    assert len(calls) == 1
    assert excinfo.value.status_code == 400


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("refused"),
        httpx.ReadTimeout("too slow"),
    ],
)
async def test_transport_errors_are_retried(error: httpx.TransportError) -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) < 3:
            raise error
        return httpx.Response(200, json=load_fixture("vllm/structured_success.json"))

    await _ask(_client(handler))
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_persistent_transport_error_reports_the_cause() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    with pytest.raises(VllmRequestError, match="ConnectError"):
        await _ask(_client(handler))


@pytest.mark.asyncio
async def test_a_schema_violation_is_never_retried() -> None:
    """It needs a different request, not the same one again -- Phase 6 re-asks with feedback."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json=load_fixture("vllm/content_violates_schema.json"))

    with pytest.raises(SchemaValidationError):
        await _ask(_client(handler))
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_complete_text_returns_the_raw_reply() -> None:
    client = _client(_responder("vllm/content_not_json.json"))
    text = await client.complete_text([Message(role="user", content="hello")])
    assert text.startswith("Sure!")


@pytest.mark.asyncio
async def test_images_survive_into_the_payload() -> None:
    handler, seen = _recording()
    client = _client(handler)
    await client.complete_structured(
        [
            Message(
                role="user",
                content="does this match?",
                images=(ImageContent(url="data:image/png;base64,AAAA"),),
            )
        ],
        Breakdown,
    )
    body = json.loads(seen[0].content)
    parts = body["messages"][0]["content"]
    assert parts[0]["type"] == "text"
    assert parts[1]["image_url"]["url"] == "data:image/png;base64,AAAA"


@pytest.mark.asyncio
async def test_an_injected_client_is_not_closed_by_aclose() -> None:
    transport = httpx.MockTransport(_responder("vllm/structured_success.json"))
    inner = httpx.AsyncClient(transport=transport)
    client = VllmClient("director", VllmRoleSettings(model_id="m"), client=inner, retry=NO_WAIT)
    await client.aclose()
    assert not inner.is_closed
    await inner.aclose()


@pytest.mark.asyncio
async def test_an_owned_client_is_closed_by_aclose() -> None:
    client = VllmClient("director", VllmRoleSettings(model_id="m"), retry=NO_WAIT)
    await client.aclose()
    assert client._client.is_closed


@pytest.mark.asyncio
async def test_context_manager_closes_an_owned_client() -> None:
    async with VllmClient("director", VllmRoleSettings(model_id="m"), retry=NO_WAIT) as client:
        inner = client._client
    assert inner.is_closed


def test_backoff_is_exponential_and_capped() -> None:
    retry = HttpRetrySettings(
        initial_backoff_seconds=1.0, backoff_multiplier=2.0, max_backoff_seconds=5.0
    )
    assert [retry.delay_for(n) for n in (1, 2, 3, 4, 5)] == [1.0, 2.0, 4.0, 5.0, 5.0]


@pytest.mark.asyncio
async def test_configured_request_options_reach_every_request() -> None:
    handler, seen = _recording()
    settings = VllmRoleSettings(
        model_id="m", request_options={"chat_template_kwargs": {"enable_thinking": False}}
    )
    client = VllmClient(
        "director",
        settings,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        retry=NO_WAIT,
    )
    await _ask(client)
    body = json.loads(seen[0].content)
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["response_format"]["type"] == "json_schema"
