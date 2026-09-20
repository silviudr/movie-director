# Validation: Phase 5 — vLLM Adapter

## Automated

- [ ] `pytest`, `ruff check .`, `ruff format --check .`, `mypy` all exit 0

### Specific assertions required

- [ ] A successful call returns a validated Pydantic instance, not a dict
- [ ] The outgoing payload carries `response_format.json_schema.schema` equal to
      `schema.model_json_schema()` — the asked-for contract and the validated contract are the same
- [ ] `Authorization: Bearer` present when an API key is configured, absent when not
- [ ] Non-JSON content raises `VllmSchemaError`; `feedback` is non-empty
- [ ] Schema-violating content raises `VllmSchemaError`; `feedback` names the offending field
- [ ] Empty `choices` and an unparseable body both raise `VllmResponseError`
- [ ] 500 → 200 succeeds with exactly 2 requests
- [ ] Persistent 500 raises `VllmRequestError` after exactly `max_attempts` requests
- [ ] 429 retried; `Retry-After` honoured and capped by `max_backoff_seconds`
- [ ] 400 raises immediately with exactly 1 request
- [ ] `ConnectError` and `ReadTimeout` are retried
- [ ] **A schema violation is never retried** — exactly 1 request
- [ ] `aclose()` closes an owned client and leaves an injected one open
- [ ] Images appear in the payload as OpenAI content parts; text-only messages stay plain strings
- [ ] `image_from_bytes` produces a `data:` URI that decodes back to the original bytes

## Manual

- [ ] Stages will be able to type against `ChatClient`; nothing forces a dependency on `VllmClient`
- [ ] `VllmSchemaError.feedback` reads as something a model could act on — the Phase 6 re-ask
      depends on it
- [ ] Error messages name the role, the endpoint, and the attempt count
- [ ] `adapters/` imports nothing from `stages/`; dependency direction stays one-way
- [ ] No vendor name is hardcoded — the model id always comes from settings
- [ ] Retry never sleeps in tests

## Principle Check

- [ ] **No GPU required** — every path including timeouts and retry exhaustion runs through
      `MockTransport`; the suite opens no sockets
- [ ] **Narrow interfaces** — `ChatClient` Protocol, with the real client exercised via a fake
      transport rather than replaced by a stub
- [ ] **Nothing machine-specific** — base URL, model id, key and timeout all from Phase 4 settings
- [ ] **Reproducibility** — *N/A this phase*; `Take` records the model id at generation time
- [ ] **Caption safety** — *N/A.* No prompt construction here

## Constitution Consistency

- [ ] Runtime dependencies unchanged: `pydantic`, `pydantic-settings`, `httpx`
- [ ] No workflow-orchestration dependency (ADR-001)
- [ ] `pipeline/` still does not import `adapters/` or `config/`

## Definition of Done

All automated checks green, all manual checks confirmed, roadmap Phase 5 ticked and marked
`(Complete)`, `CHANGELOG.md` updated via the changelog skill, merged into `main` and pushed.
