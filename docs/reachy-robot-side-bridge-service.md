# Reachy Mini Robot-Side Bridge Service

## Purpose

The robot-side bridge is the lightweight service running on the Reachy Mini itself. Its job is to expose Reachy's physical capabilities through a narrow, safety-aware HTTP contract.

It is deliberately **not** the LLM brain and not a general-purpose remote-control API. Hermes/JARVIS remains the reasoning layer; the robot-side bridge owns bounded hardware surfaces:

- ears: microphone capture and bounded utterance listening
- mouth: speaker playback / TTS audio payload playback
- eyes: camera metadata and snapshots
- wake: wake observations and wake-worker lifecycle
- body: safe motion lifecycle and semantic motion intents
- state: health, diagnostics, events, session activity, and stop handling

In short:

```text
Hermes / JARVIS brain
  -> Reachy MCP or HTTP client on devmac
  -> robot-side bridge: http://<reachy-host>:9123
  -> Reachy Mini SDK + daemon + hardware
```

The bridge exists so higher-level agents can ask for things like “say this”, “listen once”, “enter speaking posture”, or “take a camera snapshot” without gaining raw, unsafe access to robot motors or media streams.

## Current live service identity

Current observed production-shaped target:

```text
Reachy app bridge URL: http://192.168.88.113:9123
Reachy daemon URL:     http://192.168.88.113:8000
App id:                jarvis-reachy-bridge
Bridge version:        0.2.10
API schema:            jarvis-reachy-bridge-api/v2
```

Read-only checks currently observed:

```text
GET /health              -> ok: true
GET /camera/specs        -> available: true, adapter: reachy_sdk_camera, resolution: 1280x720
GET /wake/worker/status  -> ok: true, backend: openwakeword, configured: false, running: false
GET daemon /api/state/full -> live Reachy state available
```

The bridge reported:

```text
media_present: true
supervised_live_enabled: true
motion_enabled: false
session_active: false
wake_enabled: true
wake_backend: openwakeword
wake_phrases: hey jarvis, jarvis
wake_confidence_threshold: 0.14
```

Interpretation: the service is alive and can see SDK media/camera capability, but live motion is still gated/off. Wake worker status is exposed, though the worker was not configured/running at the time of the check.

## Where it fits in the full stack

```text
Chat app / Discord / dashboard / Hermes API
  -> Hermes profile, e.g. reachy-mini
  -> Reachy MCP bridge on devmac
  -> HTTP request to robot-side app bridge :9123
  -> Reachy SDK-local media/camera/motion operations
  -> Reachy daemon :8000 for native state
```

Important split:

```text
Robot-side bridge (:9123)
  Owns actual Reachy SDK media/camera/motion interaction.

Mac-side MCP / Hermes profile
  Owns LLM turns, memory, policy, provider selection, tool orchestration.

Dashboard/body adapter (:9124 on devmac)
  Optional operator UI / proxy / state adapter, not the primary brain-to-robot bus.
```

## Service responsibilities

### 1. Health and diagnostics

The bridge exposes cheap liveness and deeper diagnostics:

```text
GET /health
GET /diagnostics
GET /events
```

Use `/health` for normal readiness checks. Use `/diagnostics` when investigating media/camera/perception/latency issues. Keep `/events` sanitized: no approval tokens, raw audio, or raw image payloads.

### 2. Session lifecycle

```text
POST /session/start
POST /session/end
```

These mark the robot-side interaction state. They are useful for turn-taking:

```text
wake detected
  -> session/start
  -> ack / listen / answer
  -> session/end
  -> idle / wake re-arm
```

The bridge keeps `session_active` so wake/session conflict rules can suppress duplicate wake events while a turn is already active.

### 3. Speech output / TTS playback

```text
POST /say
```

This is the robot mouth endpoint.

The bridge can accept:

- text metadata for external/Hermes TTS flows
- audio WAV payloads for direct playback through Reachy's speaker
- duration/sample-rate metadata
- interrupt semantics
- runtime approval token when live speaker playback is gated

Typical payload shape:

```json
{
  "text": "Hello Sammy. I am awake and listening.",
  "voice": "default",
  "sample_rate_hz": 24000,
  "duration_s": 2.0,
  "interrupt": true,
  "audio_wav_b64": "<optional base64 WAV payload>",
  "approval_token": "<runtime-only token, never log this>"
}
```

For documentation and reporting, distinguish these outcomes:

```text
Good physical-mouth evidence:
  ok: true
  transport: reachy_sdk_local_media
  status: played_audio_payload
  mock: false

Weak/metadata-only evidence:
  accepted_text_for_external_tts
  metadata_only_no_audio_payload
  mock_speaker
```

A successful HTTP response is not automatically proof that the robot spoke in the room. The contract should report playback status clearly; operator-heard audio is the final proof during supervised testing.

### 4. Listening / microphone capture

```text
POST /listen
POST /listen/utterance
```

`/listen/utterance` is the canonical ears endpoint. It should capture one bounded speech island, not stream continuous raw microphone audio through Hermes.

Typical payload shape:

```json
{
  "max_duration_s": 8,
  "no_speech_timeout_s": 3,
  "transcribe": true,
  "include_audio_wav_b64": false,
  "include_trimmed_audio_wav_b64": false,
  "approval_token": "<runtime-only token>"
}
```

Recommended behavior:

- Capture full audio internally for diagnostics if needed.
- Trim to a speech island for STT handoff.
- Return transcript and timing metadata.
- Omit raw audio payloads by default.
- Only include full or trimmed WAV base64 when explicitly supervised/debugging.

Good metadata to return:

```text
stop_reason
voice_detected
speech_start_s
speech_end_s
speech_duration_s
stt_audio.trimmed
stt_audio.thresholds
transcript
```

### 5. Wake events and wake worker

```text
POST /wake/detect
GET  /wake/worker/status
POST /wake/worker/start
POST /wake/worker/stop
POST /wake/worker/run-once
```

Wake is event-based. The bridge should consume bounded observations such as:

```json
{
  "backend": "openwakeword",
  "phrase": "jarvis",
  "confidence": 0.42,
  "manual_trigger": false,
  "source": "reachy_wake_worker"
}
```

Supported wake backend categories:

```text
manual               Safe UI/operator trigger path.
mock                 Deterministic tests.
stt_phrase_fallback  Transcript-based phrase gate after bounded listen.
openwakeword         Primary local wake engine candidate.
porcupine            Planned/licensed fallback.
```

Wake/listen/speak should be serialized:

```text
wake worker armed
  -> wake detected
  -> stop/suppress wake worker during active turn
  -> play acknowledgement
  -> listen for command
  -> run Hermes turn
  -> speak response
  -> end session
  -> re-arm wake worker
```

This prevents the wake worker, speaker, and microphone from fighting over SDK media resources.

### 6. Camera / vision

```text
GET  /camera/specs
POST /camera/snapshot
```

`/camera/specs` is safe metadata:

```json
{
  "ok": true,
  "available": true,
  "adapter": "reachy_sdk_camera",
  "camera_class": "GStreamerCamera",
  "resolution": [1280, 720]
}
```

For snapshots, prefer metadata or file-path handoff for vision tooling. Avoid printing raw base64 payloads into chat/logs.

Recommended snapshot payload:

```json
{
  "for_vision": true,
  "include_image_b64": false,
  "approval_token": "<runtime-only token if required>"
}
```

### 7. Motion and body language

```text
POST /emotion
POST /motion/intent
POST /action
POST /shutdown
```

The bridge is the **single physical motion owner**. Hermes and MCP clients request semantic, bounded motion intents. They do not send raw high-frequency motor targets.

Preferred endpoint:

```text
POST /motion/intent
```

Example payload:

```json
{
  "intent": "listening",
  "intensity": 0.4,
  "duration_s": 2.0,
  "reason": "wake_acknowledgement",
  "approval_token": "<runtime-only token if live motion is enabled>"
}
```

Typical semantic intents:

```text
idle
listening
thinking
speaking
acknowledge
small_nod
happy
surprised
```

`/action` is a compatibility/lifecycle wrapper for named actions such as:

```text
wake
sleep
look_at_user
acknowledge
small_nod
thinking_pose
speaking_motion
happy
surprised
idle
stop
hard_stop
```

Safety rules:

- `motion_enabled` must be explicit.
- Routine `stop` means graceful idle/queue stop.
- `hard_stop` is explicit emergency semantics.
- Live motion requires supervised approval.
- No raw pose streaming from Hermes.
- Motion should target the current pose before enabling torque where the SDK supports it.

## Environment variables on the robot-side bridge

Representative robot-side bridge environment:

```bash
# Bind locally by default; expose on LAN only for approved sessions.
export JARVIS_REACHY_BRIDGE_BIND_HOST=127.0.0.1

# Live media/motion gates.
export JARVIS_REACHY_BRIDGE_SUPERVISED_LIVE=0
export JARVIS_REACHY_BRIDGE_APPROVAL_TOKEN="${JARVIS_REACHY_BRIDGE_APPROVAL_TOKEN:-}"

# Wake defaults.
export JARVIS_REACHY_BRIDGE_WAKE_ENABLED=0
export JARVIS_REACHY_WAKE_BACKEND=manual
export JARVIS_REACHY_BRIDGE_WAKE_QUIET_HOURS_START_HOUR=
export JARVIS_REACHY_BRIDGE_WAKE_QUIET_HOURS_END_HOUR=

# Startup cue is opt-in.
export JARVIS_REACHY_BRIDGE_STARTUP_CUE_ENABLED=0
export JARVIS_REACHY_BRIDGE_STARTUP_CUE_WAV_PATH=.hermes/reachy-voice-cache/startup/reachy_bridge_ready.wav
```

Rules:

- Do not commit or document real token values.
- Use dotenv/local runtime env for secrets.
- Keep supervised live off unless the operator has explicitly opened a live session.
- Keep wake disabled or manual unless calibrated and supervised.
- Use `0.0.0.0` binding only when LAN access is deliberately required.

## Endpoint quick reference

```text
GET  /health
GET  /diagnostics
GET  /events

POST /session/start
POST /session/end

POST /say
POST /listen
POST /listen/utterance

POST /wake/detect
GET  /wake/worker/status
POST /wake/worker/start
POST /wake/worker/stop
POST /wake/worker/run-once

GET  /camera/specs
POST /camera/snapshot

POST /emotion
POST /motion/intent
POST /action
POST /shutdown
```

## Read-only smoke checks

These are safe checks and should not trigger audio, image capture, or movement:

```bash
curl -sS http://192.168.88.113:9123/health | python -m json.tool
curl -sS http://192.168.88.113:9123/events | python -m json.tool
curl -sS http://192.168.88.113:9123/wake/worker/status | python -m json.tool
curl -sS http://192.168.88.113:9123/camera/specs | python -m json.tool
curl -sS http://192.168.88.113:8000/api/state/full | python -m json.tool
```

Expected themes:

```text
/health ok: true
app: jarvis-reachy-bridge
api_schema: jarvis-reachy-bridge-api/v2
camera adapter: reachy_sdk_camera
raw motion disabled unless deliberately opened
wake/session state visible
no secrets or media payloads in output
```

## Supervised audio-only smoke

Only run this with operator approval and a runtime approval token loaded from env/dotenv. Do not paste token values into shell history, docs, or reports.

Conceptual request:

```bash
curl -sS http://192.168.88.113:9123/say \
  -H 'Content-Type: application/json' \
  -d '{
    "text": "I am here.",
    "duration_s": 1.5,
    "interrupt": true,
    "approval_token": "<runtime-only token>"
  }' | python -m json.tool
```

If using cached WAV micro-utterances, send `audio_wav_b64` from a local script that reads the token from env. Do not print the base64 payload.

Success criteria:

```text
[ ] request returns ok: true
[ ] transport/status indicates real Reachy speaker path
[ ] response is not mock_speaker or metadata-only
[ ] operator hears the audio
```

## Supervised full turn shape

```text
1. Read-only health/spec/status probes pass.
2. Wake worker calibration/status is known.
3. Operator opens only the required live gates.
4. Wake phrase or manual wake event starts a session.
5. Bridge plays immediate short acknowledgement.
6. Bridge captures one bounded utterance.
7. Hermes/JARVIS processes transcript via reachy-mini profile/session.
8. Hermes generates response text/audio.
9. Bridge plays response through Reachy speaker.
10. Bridge returns to idle and re-arms wake worker.
```

Do not call this production-ready until the real-room loop has been performed with Sammy present and the interaction feels natural enough.

## Deployment shape

The current robot deployment target is:

```text
reachy_apps/jarvis_reachy_bridge
Reachy app class: jarvis_reachy_bridge.main:JarvisReachyBridgeApp
```

The current Mac-side/body adapter target is separate and should not be deployed to the robot by default:

```text
reachy_apps/jarvis_reachy_body
Runs on devmac as local adapter / proxy on 127.0.0.1:9124
```

Package locally:

```bash
cd /Users/devmac/projects/jarvis-dashboard
bash scripts/package_reachy_apps.sh --clean
```

Dry-run deploy preview:

```bash
bash scripts/deploy_reachy_bundle.sh --app jarvis_reachy_bridge --dry-run
```

Supervised robot deployment, only with explicit live approval:

```bash
REACHY_HOST=192.168.88.113 \
bash scripts/deploy_reachy_bundle.sh --app jarvis_reachy_bridge
```

The deploy helper is expected to:

```text
1. SSH sanity check
2. back up existing remote app dir
3. copy package to robot
4. create/update app-local virtualenv
5. pip install -e .
6. clean installer/build caches
7. verify app import
8. stop old process via pid file
9. restart JarvisReachyBridgeApp().wrapped_run()
10. poll /health
```

Manual supervised start shape on the robot:

```bash
cd ~/jarvis_reachy_bridge
. .venv/bin/activate
nohup python - <<'PY' > ~/jarvis_reachy_bridge.log 2>&1 &
from jarvis_reachy_bridge.main import JarvisReachyBridgeApp
JarvisReachyBridgeApp().wrapped_run()
PY
echo $! > ~/jarvis_reachy_bridge.pid
```

Manual stop:

```bash
kill "$(cat ~/jarvis_reachy_bridge.pid)" 2>/dev/null || true
rm -f ~/jarvis_reachy_bridge.pid
```

## Operating principles

1. **Robot owns hardware timing.** Hermes requests intent; bridge executes safely.
2. **Media is bounded.** One utterance, one playback, one snapshot. No raw continuous media dumping into chat.
3. **Motion is semantic.** No raw motor target streams from agents.
4. **Safe closed by default.** Read-only status is open; live mic/speaker/camera/motion is gated.
5. **Stop must always be available.** Routine stop idles; hard stop is explicit.
6. **No secret/media leakage.** Tokens, auth headers, raw WAV/base64, and camera payloads stay out of docs and logs.
7. **Health is not production readiness.** Passing `/health` means the bridge is reachable, not that the full wake-listen-Hermes-speak loop is proven.

## Common failure modes

```text
HTTP 200 but ok: false
  Inspect semantic status. Do not treat as success.

metadata_only_no_audio_payload
  Request accepted, but robot may not have spoken.

mock_speaker / mock camera / mock motion
  Contract path works, but not live hardware proof.

wake worker not re-armed after failure
  Robot appears deaf after a failed turn. Cleanup must re-arm or report clearly.

motion_enabled false
  Correct safe default. Do not escalate without operator approval.

full audio/image base64 in logs
  Bug. Redact and switch to file-path/metadata handoff.

old process still owns :9123
  Kill stale bridge process/PID, restart, then verify /health version/schema.
```

## Go/no-go language

Use precise labels:

```text
GO for read-only status checks
  /health, /camera/specs, /wake/worker/status, daemon state.

GO for supervised activation testing
  Health passes and operator is present to open live gates.

NO-GO for unattended production body
  Until a full real-room wake -> ack -> listen -> Hermes -> TTS -> speaker -> idle/re-arm loop passes.
```
