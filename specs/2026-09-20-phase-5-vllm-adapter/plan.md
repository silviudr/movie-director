# Plan: Phase 5 — vLLM Adapter

---

## Group 1: Errors

1. `adapters/errors.py`:
   - `AdapterError(PipelineError)`
   - `VllmRequestError` — transport or HTTP failure after retries; carries `role`, `url`,
     `attempts`, `status_code | None`
   - `VllmResponseError` — a reply that is not a usable chat completion (unparseable body, no
     choices, no content)
   - `VllmSchemaError` — content parsed but did not satisfy the schema; carries `schema_name`,
     `raw_content`, and a `feedback` string written for a model to act on

---

## Group 2: Messages

2. `adapters/messages.py`:
   - `ImageContent` — `url: str`, either `http(s)://` or a `data:` URI
   - `image_from_bytes(data, media_type) -> ImageContent` — base64 `data:` URI helper
   - `Message` — `role: Literal["system", "user", "assistant"]`, `content: str`,
     `images: tuple[ImageContent, ...] = ()`
   - `Message.to_payload()` — a plain string when there are no images, OpenAI content parts when
     there are

---

## Group 3: Protocol

3. `adapters/protocols.py` — `ChatClient(Protocol)` with `complete_structured` and `complete_text`,
   generic over the response model. Stages type against this, never against `VllmClient`.

---

## Group 4: Client

4. `adapters/vllm.py` — `HttpRetrySettings`, frozen: `max_attempts >= 1`,
   `initial_backoff_seconds >= 0`, `backoff_multiplier >= 1`, `max_backoff_seconds >= 0`.
   `delay_for(attempt)` computes capped exponential backoff.

5. `VllmClient`:
   - `__init__(role_name, settings, *, client=None, retry=None)` — builds its own
     `httpx.AsyncClient` only when one is not supplied; ownership determines who closes it
   - async context manager; `aclose()` closes only a client it created
   - `_request(payload)` — POST `{base_url}/chat/completions`, Authorization header when an API key
     is configured, role timeout applied
   - retry loop: transport errors, 408, 429 and 5xx retried up to `max_attempts` with backoff;
     `Retry-After` honoured when parseable and capped; other 4xx raise immediately
   - `complete_text(messages, **options) -> str`
   - `complete_structured(messages, schema, **options) -> ModelT`:
     - `response_format = {"type": "json_schema", "json_schema": {"name": ..., "schema":
       schema.model_json_schema(), "strict": True}}`
     - extracts `choices[0].message.content`, raising `VllmResponseError` if the shape is wrong
     - `schema.model_validate_json`, raising `VllmSchemaError` with `feedback` on failure
     - content that is not JSON at all also raises `VllmSchemaError` — it is a model-output problem
       and Phase 6 should re-ask, not retry blindly

6. `adapters/__init__.py` re-exports with `__all__`.

---

## Group 5: Fixtures and Tests

7. `tests/fixtures/vllm/` — canned JSON: a successful structured completion, one whose content is
   not JSON, one whose content is JSON violating the schema, one with an empty `choices` array.
   `tests/fixtures/__init__.py` with a `load_fixture(name)` helper.

8. `tests/test_messages.py` — plain-string payload without images; content parts with images;
   `image_from_bytes` produces a valid `data:` URI that round-trips.

9. `tests/test_vllm_client.py`, all through `httpx.MockTransport`:
   - success returns a validated model instance
   - the outgoing request carries the model id, the messages, and a `json_schema` response format
     whose schema matches `schema.model_json_schema()`
   - an API key becomes an `Authorization: Bearer` header; absent when unset
   - non-JSON content raises `VllmSchemaError` with non-empty `feedback`
   - schema-violating content raises `VllmSchemaError` whose `feedback` names the offending field
   - empty `choices` raises `VllmResponseError`
   - a body that is not JSON raises `VllmResponseError`
   - 500 then 200 succeeds, and the transport saw exactly two requests
   - 500 every time raises `VllmRequestError` after exactly `max_attempts` requests
   - 429 is retried; `Retry-After` is honoured and capped
   - 400 raises immediately, with exactly one request made
   - `httpx.ConnectError` is retried; `httpx.ReadTimeout` is retried
   - a schema violation is **not** retried — exactly one request
   - an injected client is not closed by `aclose()`; an owned one is
   - multimodal: images survive into the outgoing payload as content parts

10. Zero-backoff retry settings throughout, so retry paths run at full speed. No test opens a real
    socket.
