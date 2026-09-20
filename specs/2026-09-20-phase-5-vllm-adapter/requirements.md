# Requirements: Phase 5 — vLLM Adapter

## Scope

One async client serving all three language and vision roles, and the error vocabulary the stages
above it will branch on. This is the first phase that touches the outside world, so the seam drawn
here is inherited by Phases 6, 7 and 9.

### In scope

| Module | Contents |
|---|---|
| `adapters/errors.py` | `AdapterError` and its subclasses |
| `adapters/messages.py` | `Message`, `ImageContent`, and the OpenAI content-part encoding |
| `adapters/protocols.py` | `ChatClient` — the Protocol stages depend on |
| `adapters/vllm.py` | `VllmClient`, `HttpRetrySettings` |

### Explicitly NOT in scope

- No stage uses it yet — Phases 6, 7 and 9.
- No prompt templates. They belong to the stages that own them.
- No token-usage accounting. Worth having eventually for cost visibility; not needed to make the
  pipeline correct, and `Take` already records the model id for provenance.
- No streaming. Every call in this pipeline wants a complete structured object, not tokens as they
  arrive.

## Decisions

All three questions were put to the user; all three took the recommended option.

- **Structured output via OpenAI `response_format: json_schema`.** Portable across vLLM 0.6+ and any
  other OpenAI-compatible server. vLLM's own `guided_json` would likely work on more builds, but it
  would tie the adapter to one server — the precise coupling Principle 5 exists to prevent. The
  JSON Schema is generated from the Pydantic model, so the contract the model is asked to satisfy
  and the contract we validate against cannot drift apart.

- **Retry transport errors, 408, 429 and 5xx with bounded exponential backoff; never retry 4xx or a
  schema violation.** A malformed model response needs a *different* request — Phase 6 re-asks with
  the validation error attached — so retrying it unchanged would waste tokens and discard the
  feedback. `Retry-After` is honoured when present and parseable, capped by the backoff ceiling.

- **`httpx.MockTransport` with canned fixtures, not a stand-in client.** Tests drive the real
  `VllmClient` through a fake transport, so request construction, structured-output wiring, retry
  behaviour, error mapping and response parsing are all genuinely exercised. A stub client would
  have tested nothing but itself.

### Consequent design choices

- **`VllmSchemaError` carries `feedback`** — a formatted, model-readable description of what was
  wrong with the response. This is the hook Phase 6's bounded re-ask loop consumes. Without it the
  adapter would be discarding exactly the information the next phase needs.
- **Retry settings live in the adapter, not config.** `HttpRetrySettings` is a constructor argument
  with sane defaults. Phase 10's composition root is the right place to decide whether it is worth
  surfacing in `movie-director.toml`; deciding now would be guessing.
- **The client does not own its `httpx.AsyncClient` when one is supplied.** Passing a client in
  means the caller closes it — this is what makes `MockTransport` injection clean, and it lets a
  real run share one connection pool across roles.
- **Backoff is injectable.** Tests configure zero backoff rather than sleeping, so the retry paths
  are exercised at full speed.

## Context

### Mission principles in play

- **Principle 5 (stages replaceable, contracts not)** — the wire format stays standard, and stages
  depend on the `ChatClient` Protocol rather than on `VllmClient`.
- **Principle 3** — nothing here requires a server. Every path, including timeouts and 5xx retry
  exhaustion, is reachable through `MockTransport`.
- **Open-source audience** — errors must say which role, which endpoint, and how many attempts.

### Stack pointers

- `httpx` is already a runtime dependency; no new ones.
- `VllmRoleSettings` from Phase 4 supplies base URL, model id, API key and timeout.
- The multimodal path exists now but is first used by the Evaluator in Phase 9. It is built here
  because the alternative is reopening the adapter later to add it.
