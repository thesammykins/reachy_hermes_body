# Reachy Hermes Body Technical Spec

## Architecture

- Keep the upstream conversation app structure and add `hermes` as another backend provider.
- Use a dedicated Hermes body handler for headless operation instead of forcing Hermes through the realtime audio streaming handlers.
- Keep OpenAI, Gemini, Hugging Face, profiles, tool loading, motion helpers, camera helpers, and startup settings intact unless they need package-name updates.

## Configuration

- Add env-backed defaults:
  - `BACKEND_PROVIDER=hermes`
  - `HERMES_BASE_URL=http://127.0.0.1:8642/v1`
  - `HERMES_API_KEY`, falling back to `API_SERVER_KEY`
  - `HERMES_MODEL=reachy-mini`
  - `HERMES_CONVERSATION_ID=reachy-hermes-body`
  - `MLX_STT_BASE_URL=http://127.0.0.1:18080/v1`
  - `MLX_STACK_API_KEY`
  - `REACHY_BRIDGE_BASE_URL=http://127.0.0.1:9123`
  - `REACHY_DAEMON_BASE_URL=http://127.0.0.1:8000`
  - `JARVIS_REACHY_BRIDGE_APPROVAL_TOKEN`
- Redact all configured secret values in logs and status payloads.

## Runtime Flow

- `HermesBodyHandler.start_up()` owns the perpetual loop:
  - poll `GET /wake/events/next?timeout_s=...`
  - start a bridge session
  - speak a short acknowledgement with `/say`
  - request a bounded `/listen/utterance`
  - transcribe returned WAV payload through MLX STT, falling back to bridge transcript if present
  - send transcript to Hermes `/responses`
  - speak parsed response text through `/say` unless the Hermes payload shows a Reachy speech tool call
  - end the bridge session in `finally`
- Manual supervised turns reuse the same turn function and can provide a typed transcript to skip live microphone capture.

## Interfaces

- `HermesClient.create_response(text)` posts OpenAI-style Responses API JSON.
- `MlxSttClient.transcribe_wav(wav_bytes)` posts OpenAI-compatible multipart audio to `/audio/transcriptions`.
- `ReachyBridgeClient` wraps health, daemon state, wake status, wake polling, session start/end, say, and bounded listen.
- `LocalStream` detects bridge-loop handlers and starts only the handler plus log-drain task, avoiding local SDK recorder/player contention.

## Testing

- Add focused tests for clients with mocked `httpx.AsyncClient`.
- Add body-handler tests for manual transcript turns, cleanup on Hermes failure, and speech suppression.
- Update config and console tests for the new `hermes` backend while preserving existing provider behavior.
