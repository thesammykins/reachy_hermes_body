# Hermes Agent API — Profile Chat Quick Reference

## Docs

- API Server docs: https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server
- General docs: https://hermes-agent.nousresearch.com/docs/

## Base URL

```text
http://localhost:8642/v1
```

## Auth

```http
Authorization: Bearer <API_SERVER_KEY>
```

## Enable the API server

Add to `~/.hermes/.env`:

```bash
API_SERVER_ENABLED=true
API_SERVER_KEY=change-me-local-dev
API_SERVER_PORT=8642
API_SERVER_HOST=127.0.0.1
```

Start Hermes gateway:

```bash
hermes gateway run
```

## Chat Completions API

```bash
curl http://localhost:8642/v1/chat/completions \
  -H "Authorization: Bearer <API_SERVER_KEY>" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "hermes-agent",
    "messages": [
      {"role": "user", "content": "Hello Hermes"}
    ],
    "stream": false
  }'
```

## Stateful Responses API

Use this when the chat app wants Hermes to preserve server-side conversation state.

```bash
curl http://localhost:8642/v1/responses \
  -H "Authorization: Bearer <API_SERVER_KEY>" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "hermes-agent",
    "input": "Hello Hermes",
    "conversation": "my-chat-session",
    "store": true
  }'
```

Continue the same conversation:

```bash
curl http://localhost:8642/v1/responses \
  -H "Authorization: Bearer <API_SERVER_KEY>" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "hermes-agent",
    "input": "Continue from where we left off",
    "conversation": "my-chat-session",
    "store": true
  }'
```

## Using specific Hermes profiles

Hermes profiles are process-scoped. To chat with a specific profile, run an API server under that profile.

Example: `reachy-mini`

```bash
API_SERVER_ENABLED=true \
API_SERVER_PORT=8643 \
API_SERVER_MODEL_NAME=reachy-mini \
hermes --profile reachy-mini gateway run
```

Then point the chat app at:

```text
http://localhost:8643/v1
```

And use:

```json
{
  "model": "reachy-mini",
  "input": "Wake up and introduce yourself",
  "conversation": "reachy-mini-chat",
  "store": true
}
```

## Model discovery

```bash
curl http://localhost:8643/v1/models \
  -H "Authorization: Bearer <API_SERVER_KEY>"
```

## Useful endpoints

```text
GET  /v1/models
GET  /v1/capabilities
GET  /health
POST /v1/chat/completions
POST /v1/responses
GET  /v1/responses/{id}
POST /v1/runs
GET  /v1/runs/{run_id}
GET  /v1/runs/{run_id}/events
POST /v1/runs/{run_id}/stop
```

## Important note

Run one API server per profile, usually on a different port. There is not a per-request `profile` parameter; the active profile is selected when starting the Hermes process.
