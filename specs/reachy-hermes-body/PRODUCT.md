# Reachy Hermes Body Product Spec

## Problem

Reachy Mini needs a local, always-available body app that uses Hermes as the reasoning layer and local MLX speech services for transcription, while preserving the original conversation app's Reachy motion/profile/tool patterns where they still apply.

## User Experience

- The app runs as "Reachy Hermes Body" on Reachy Mini and waits for the configured wake phrase, primarily "Hey Jarvis".
- On wake, Reachy acknowledges promptly, captures one bounded utterance, transcribes it through the MLX gateway, sends the text to Hermes, then speaks the final answer through the Reachy bridge.
- The loop returns to idle after every turn, even when transcription, Hermes, or speech playback fails.
- The settings page shows whether Hermes, MLX STT, the Reachy bridge, the wake worker, and the daemon are reachable.
- A manual supervised test turn is available from the settings page so the body loop can be tested before relying on wake detection.

## Invariants

- Do not log or persist bearer tokens, approval tokens, raw WAV/base64 audio, or camera payloads.
- Live media and speech use the Reachy bridge safety contract, including the runtime approval token when required.
- The app reports wake-worker readiness clearly; it must not silently claim always-on wake is active when the bridge says it is unconfigured or stopped.
- Hermes owns reasoning and tool decisions. The app owns wake/session sequencing and fallback speech only when Hermes did not already speak through a Reachy tool.

## Success Criteria

- The app can be installed and discovered as `reachy_hermes_body` with command `reachy-hermes-body`.
- In headless mode, a manual test transcript reaches Hermes and can be spoken through the bridge.
- In supervised live mode, a full wake -> acknowledge -> listen -> STT -> Hermes -> speak -> idle turn completes or fails with clean session cleanup.
- Existing upstream unit tests continue to pass after the package rename, with new tests covering Hermes/MLX/bridge contracts.

## Validation

- Unit tests cover config parsing, response parsing, secret redaction, MLX multipart calls, bridge failures, body loop cleanup, and speech suppression when Hermes already used a speech tool.
- Local validation runs `uv run pytest`, `uv run ruff check .`, `uv run mypy src/`, and `reachy-mini-app-assistant check .` under Python 3.13.
- Read-only live probes verify Hermes, Reachy bridge, wake status, and Reachy daemon before supervised activation.
