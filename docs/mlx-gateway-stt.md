# MLX Gateway STT Contract

## Base URL

- Local: `http://127.0.0.1:18080/v1`
- LAN/Tailscale: `http://<mac-host-or-tailscale-ip>:18080/v1`
- Reachy Hermes Body default: `MLX_STT_BASE_URL`, which defaults to localhost and should be set per deployment.

## Auth

Send `Authorization: Bearer <MLX_STACK_API_KEY>`.

Do not log, commit, or hardcode the key.

## Transcription Endpoint

```text
POST /audio/transcriptions
```

OpenAI-compatible multipart form request.

Recommended input for robot pipelines:

- mono WAV
- PCM16
- 16 kHz

Request fields:

- `model=mlx-community/parakeet-tdt-0.6b-v2`
- `file=@/path/to/input.wav`

Expected response:

```json
{
  "text": "transcribed speech goes here"
}
```

## Minimal curl

```bash
curl -sS 'http://127.0.0.1:18080/v1/audio/transcriptions' \
  -H "Authorization: Bearer ${MLX_STACK_API_KEY}" \
  -F 'model=mlx-community/parakeet-tdt-0.6b-v2' \
  -F 'file=@/tmp/input.wav' \
  | jq .
```

## Python example

```python
import os
import requests

url = "http://127.0.0.1:18080/v1/audio/transcriptions"
headers = {"Authorization": f"Bearer {os.environ['MLX_STACK_API_KEY']}"}

with open("/tmp/input.wav", "rb") as audio:
    files = {"file": ("input.wav", audio, "audio/wav")}
    data = {"model": "mlx-community/parakeet-tdt-0.6b-v2"}
    response = requests.post(url, headers=headers, data=data, files=files, timeout=120)
    response.raise_for_status()
    print(response.json()["text"])
```

## Realtime-ish WebSocket Route

```text
ws://127.0.0.1:18080/v1/audio/transcriptions/realtime
Authorization: Bearer <MLX_STACK_API_KEY>
```

## Notes

- STT model is not eager-loaded; the first transcription may be slower.
- Gateway proxies to the local speech service on `127.0.0.1:8210`.
- Idle unload is enabled, so Parakeet should drop out of memory after the configured idle TTL.
- For Reachy-style contracts, include sidecar metadata separately: sample rate, channel count, duration, RMS/peak, capture source, and utterance/session IDs.
