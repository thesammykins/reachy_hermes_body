# Reachy Mini Bridge + Hermes MCP/TTS Quick Reference

## What this is

The Reachy bridge is the safety-aware service layer between Hermes/JARVIS and the Reachy Mini robot.

It lets Hermes interact with Reachy through bounded, semantic tools instead of directly driving robot hardware. In practice:

```text
Hermes / chat app / agent
  -> Hermes MCP tool: mcp_reachy_bridge_*
  -> reachy-bridge MCP server
  -> Reachy bridge HTTP/app service
  -> Reachy Mini SDK / mic / speaker / camera / motion layer
```

The bridge owns the robot-side surfaces:

- wake/session lifecycle
- bounded microphone listening
- TTS/speaker playback
- camera snapshots/specs
- safe motion intents/actions
- status, health, daemon state, and stop controls

Hermes owns the reasoning side:

- deciding what to say
- deciding which high-level action to request
- choosing whether to listen, speak, look, or idle
- routing tool calls safely through MCP

The key design rule is:

```text
LLM decides intent; bridge/service validates and queues; robot layer executes safely.
```

No raw high-frequency motor streaming from the LLM. Quite sensible, given the LLM occasionally thinks YAML is a personality trait.

## Current service shape

Typical local/robot topology:

```text
Hermes host / Mac
  MCP server name: reachy-bridge
  MCP tools exposed as: mcp_reachy_bridge_<tool_name>

Reachy app bridge
  Example app bridge URL: http://<reachy-host>:9123

Reachy daemon / SDK service
  Example daemon URL: http://<reachy-host>:8000
```

The exact host/ports may vary by deployment. Discover live state with:

```text
mcp_reachy_bridge_reachy_status
mcp_reachy_bridge_reachy_daemon_state
mcp_reachy_bridge_reachy_motion_status
mcp_reachy_bridge_reachy_wake_worker_status
```

## Important safety model

The Reachy MCP bridge has two broad operating modes:

```text
observe_only       Read-only/status-first mode. Safe default.
supervised_live    Live media/motion mode. Requires explicit enablement + approval token.
```

Read-only status/spec calls are safe in observe-only mode.

Live surfaces such as speech playback, microphone capture, camera payloads, wake/sleep, and motion require supervised live gating and an approval token in the runtime environment.

Do not expose or log:

- approval tokens
- API keys
- raw audio payloads
- trimmed audio payloads
- raw image/base64 camera payloads
- full private model paths/cache keys

If a bridge call fails with a structured safety/auth error, stop and report the error. Do not retry motion or media blindly.

## Core MCP tools

Hermes tool names preserve the MCP server prefix:

```text
mcp_reachy_bridge_reachy_status
mcp_reachy_bridge_reachy_daemon_state
mcp_reachy_bridge_reachy_motion_status
mcp_reachy_bridge_reachy_wake_worker_status

mcp_reachy_bridge_reachy_say
mcp_reachy_bridge_reachy_say_micro_utterance
mcp_reachy_bridge_reachy_list_micro_utterances

mcp_reachy_bridge_reachy_listen_utterance
mcp_reachy_bridge_reachy_listen

mcp_reachy_bridge_reachy_camera_specs
mcp_reachy_bridge_reachy_camera_snapshot

mcp_reachy_bridge_reachy_motion_intent
mcp_reachy_bridge_reachy_action
mcp_reachy_bridge_reachy_stop
mcp_reachy_bridge_reachy_wake
mcp_reachy_bridge_reachy_sleep
mcp_reachy_bridge_reachy_session_start
mcp_reachy_bridge_reachy_session_end
mcp_reachy_bridge_reachy_wake_detect
```

## TTS / speech output

There are two preferred speech paths.

### 1. Reusable micro-utterances

Use this for routine robot feedback such as wake acknowledgements, thinking cues, success, warning, handoff, waiting, and startup.

Tool:

```text
mcp_reachy_bridge_reachy_say_micro_utterance
```

Example categories:

```text
wake
ack
acknowledge
thinking
success
warning
waiting
handoff
startup
missed_speech
working
```

Example tool call shape:

```json
{
  "category": "ack",
  "seed": "wake acknowledgement",
  "voice": "default",
  "duration_s": 2,
  "interrupt": true
}
```

Why this is preferred:

- short, natural responses feel more embodied
- cached variants reduce latency
- generated variants can be cycled to avoid the robot sounding repetitive
- avoids making every small acknowledgement a full novel TTS generation

### 2. Novel text-to-speech

Use this when Hermes needs Reachy to say arbitrary text.

Tool:

```text
mcp_reachy_bridge_reachy_say
```

Example:

```json
{
  "text": "Hello Sammy. Reachy is online and listening.",
  "voice": "default",
  "duration_s": 5,
  "interrupt": true
}
```

The bridge can synthesize Hermes-native TTS when no WAV payload is supplied. For live robot playback, the service should confirm that audio actually reached the speaker path. Treat text acceptance as different from successful robot speech.

Good speech success evidence looks like:

```text
played_audio_payload: true
speaker/provider indicates real Reachy speaker path
mock: false
```

Weak evidence looks like:

```text
accepted_text_for_external_tts
metadata_only_no_audio_payload
mock_speaker
```

Those mean the request was accepted, not necessarily heard in the room.

## Micro-utterance asset model

Reusable cue text lives in a micro-utterance catalog. Generated/cached audio variants are stored under Hermes-managed Reachy voice asset/cache directories.

Conceptually:

```text
micro-utterance category + seed
  -> choose cached phrase/audio variant if available
  -> generate TTS only when needed/allowed
  -> play through Reachy speaker bridge
  -> update usage count / variant cycling
```

Useful inventory call:

```text
mcp_reachy_bridge_reachy_list_micro_utterances
```

Example:

```json
{
  "category": "thinking"
}
```

## Listen / STT path

For microphone capture, use bounded utterance capture rather than continuous raw streaming through chat.

Tool:

```text
mcp_reachy_bridge_reachy_listen_utterance
```

Example:

```json
{
  "max_duration_s": 8,
  "no_speech_timeout_s": 3,
  "transcribe": true,
  "include_audio_wav_b64": false,
  "include_trimmed_audio_wav_b64": false
}
```

Recommended pattern:

```text
wake detected
  -> short ack / attentive cue
  -> bounded listen_utterance
  -> STT transcript
  -> Hermes response
  -> TTS playback through reachy_say or micro-utterance
  -> session end / idle / wake re-arm
```

Do not include raw audio payloads unless explicitly debugging in a supervised context.

## Wake/session lifecycle

Useful lifecycle tools:

```text
mcp_reachy_bridge_reachy_wake_detect
mcp_reachy_bridge_reachy_session_start
mcp_reachy_bridge_reachy_session_end
mcp_reachy_bridge_reachy_wake
mcp_reachy_bridge_reachy_sleep
mcp_reachy_bridge_reachy_wake_worker_status
```

Typical wake-to-response flow:

```text
1. Wake worker detects phrase or manual wake is triggered.
2. Bridge marks session active.
3. Reachy plays immediate acknowledgement.
4. Bridge captures one bounded utterance.
5. Hermes processes the transcript.
6. Reachy speaks the response via TTS.
7. Bridge returns to idle and re-arms wake worker.
```

A good embodied acknowledgement has three phases:

```text
short immediate ack -> visible/listening cue -> command response or missed-speech fallback
```

Wake plus “mhmm” and then silence feels broken, even if every HTTP endpoint technically returned 200. Humanity remains terribly inconvenient.

## Camera and vision

Read camera capability metadata first:

```text
mcp_reachy_bridge_reachy_camera_specs
```

For snapshots:

```text
mcp_reachy_bridge_reachy_camera_snapshot
```

Recommended usage:

```json
{
  "for_vision": true,
  "include_image_b64": false
}
```

Prefer returning a local image path for analysis rather than dumping raw base64 into chat or logs.

## Motion and actions

Motion must stay semantic and bounded.

Preferred tools:

```text
mcp_reachy_bridge_reachy_motion_intent
mcp_reachy_bridge_reachy_action
mcp_reachy_bridge_reachy_stop
```

Examples of safe semantic intents/actions:

```text
listening
thinking
speaking
acknowledge
small_nod
happy
surprised
idle
look_at_user
stop
hard_stop
```

Example motion intent:

```json
{
  "intent": "listening",
  "intensity": 0.4,
  "duration_s": 2,
  "reason": "wake_acknowledgement"
}
```

Motion rules:

- clamp intensity and duration
- queue or layer actions through the bridge
- do not retry failed motion automatically
- routine stop should mean graceful idle/queue stop
- reserve hard stop for explicit safety intervention

## Minimal chat-app integration pattern

For a chat app using Hermes as the LLM/backend and Reachy as the body:

```text
Chat app
  -> Hermes API /v1/responses or /v1/chat/completions
  -> Hermes profile e.g. reachy-mini
  -> Hermes tool call to mcp_reachy_bridge_reachy_say or *_micro_utterance
  -> Reachy bridge service
  -> Reachy speaker
```

If using a dedicated Hermes profile:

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

Use server-side conversation state:

```json
{
  "model": "reachy-mini",
  "input": "Tell Reachy to greet me out loud.",
  "conversation": "reachy-mini-room-session",
  "store": true
}
```

The Hermes agent can then call the Reachy MCP tool internally, if that profile has the MCP/toolset configured.

## Example: make Reachy speak from Hermes

Preferred for routine acknowledgement:

```json
{
  "tool": "mcp_reachy_bridge_reachy_say_micro_utterance",
  "arguments": {
    "category": "ack",
    "seed": "user greeted Reachy",
    "duration_s": 2,
    "interrupt": true
  }
}
```

Preferred for novel text:

```json
{
  "tool": "mcp_reachy_bridge_reachy_say",
  "arguments": {
    "text": "Hello Sammy. I am awake, online, and only mildly concerned about what we are about to test.",
    "voice": "default",
    "duration_s": 8,
    "interrupt": true
  }
}
```

## Example: listen, answer, speak

```text
1. mcp_reachy_bridge_reachy_say_micro_utterance(category="ack")
2. mcp_reachy_bridge_reachy_listen_utterance(max_duration_s=8, transcribe=true)
3. Hermes reasons over the transcript.
4. mcp_reachy_bridge_reachy_say(text="...")
5. mcp_reachy_bridge_reachy_session_end(reason="turn_complete")
```

## Health checks before live use

Before claiming the robot is ready for live voice/body use, verify:

```text
[ ] reachy_status reports ok: true
[ ] app bridge is reachable
[ ] daemon/service is reachable
[ ] mode/safety gate matches the intended test
[ ] wake worker status is known
[ ] motion status is idle or deliberately enabled
[ ] speaker path is real, not mock
[ ] listen/STT path is available if testing ears
[ ] no raw media/secrets are being logged
[ ] operator is present for supervised live media/motion tests
```

For live TTS specifically:

```text
[ ] supervised live gate is intentionally open
[ ] approval token is present in runtime, not pasted into chat/docs
[ ] reachy_say or reachy_say_micro_utterance returns playback evidence
[ ] operator confirms audio was heard if this is a physical readiness test
```

## Common pitfalls

1. Treating HTTP 200 as proof the robot spoke. Check semantic playback evidence.
2. Dumping raw audio/image base64 through chat. Use file paths or metadata.
3. Letting the LLM stream motor targets. Use semantic intents only.
4. Leaving wake worker disabled after a failed turn. Re-arm in cleanup/finally paths.
5. Confusing mock/local-safe bridge responses with live SDK hardware proof.
6. Saying “ready for production body” after only read-only health checks. That is readiness for supervised activation testing, not unattended operation.

## Quick glossary

```text
Reachy bridge
  Safety/service layer between Hermes and robot hardware.

MCP server: reachy-bridge
  Exposes bridge functions as Hermes tools.

mcp_reachy_bridge_*
  Hermes-visible tool prefix for the Reachy MCP tools.

Micro-utterance
  Short reusable spoken cue, usually cached as TTS audio.

observe_only
  Safe default mode for status and metadata.

supervised_live
  Live mode for speaker/mic/camera/motion, gated by explicit approval.

wake worker
  Robot-side or bridge-side worker that detects wake events and starts sessions.
```
