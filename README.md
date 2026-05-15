---
title: Reachy Hermes Body
emoji: 🤖
colorFrom: blue
colorTo: gray
sdk: static
pinned: false
tags:
  - reachy_mini
  - reachy_mini_python_app
---

# Reachy Hermes Body

Reachy Hermes Body is a fork of Pollen Robotics' Reachy Mini conversation app. It keeps the original app's Reachy Mini structure, profiles, tools, settings UI, and validation flow, while adding a Hermes-backed body loop for local Jarvis-style use.

Default local topology:

- Hermes + MLX Gateway: configured with `HERMES_BASE_URL` and `MLX_STT_BASE_URL`
- Reachy bridge + daemon: configured with `REACHY_BRIDGE_BASE_URL` and `REACHY_DAEMON_BASE_URL`
- Wake source: Reachy bridge wake worker
- STT: MLX Gateway `/v1/audio/transcriptions`
- Reasoning/tool calling: Hermes `/v1/responses`
- Speech output: Reachy bridge `/say`

## Setup

Use Python 3.13 or 3.12. The current Homebrew `python3` may be 3.14, which is not compatible with the `reachy-mini` dependency stack.

```bash
uv venv --python /opt/homebrew/bin/python3.13
uv sync --group dev
cp .env.example .env
```

Fill in local secrets in `.env`:

```bash
HERMES_BASE_URL=http://<hermes-host>:8642/v1
HERMES_API_KEY=
MLX_STT_BASE_URL=http://<mlx-gateway-host>:18080/v1
MLX_STACK_API_KEY=
REACHY_BRIDGE_BASE_URL=http://<reachy-bridge-host>:9123
REACHY_DAEMON_BASE_URL=http://<reachy-daemon-host>:8000
JARVIS_REACHY_BRIDGE_APPROVAL_TOKEN=
```

Do not commit real key values.

## Run

```bash
uv run reachy-hermes-body
```

The default backend is `hermes`. Upstream-compatible `huggingface`, `openai`, and `gemini` backends remain available through `BACKEND_PROVIDER`.

## Validation

```bash
uv run pytest
uv run ruff check .
uv run mypy src/
UV_PYTHON=/opt/homebrew/bin/python3.13 uvx --from reachy-mini reachy-mini-app-assistant check .
```

Read-only live probes:

```bash
curl "$HERMES_HEALTH_URL"
curl "$REACHY_BRIDGE_BASE_URL/health"
curl "$REACHY_BRIDGE_BASE_URL/wake/worker/status"
curl "$REACHY_DAEMON_BASE_URL/api/state/full"
```

## Docs

- `docs/hermes-api-profile-chat.md`
- `docs/mlx-gateway-stt.md`
- `docs/reachy-bridge-mcp-tts.md`
- `docs/reachy-robot-side-bridge-service.md`
- `specs/reachy-hermes-body/PRODUCT.md`
- `specs/reachy-hermes-body/TECH.md`
