from __future__ import annotations
# ruff: noqa: D102,D107
import base64
import asyncio
import logging
from typing import Any
from dataclasses import dataclass

import httpx
from fastrtc import AdditionalOutputs, wait_for_item

from reachy_hermes_body.config import config
from reachy_hermes_body.tools.core_tools import ToolDependencies
from reachy_hermes_body.conversation_handler import AudioFrame, HandlerOutput, ConversationHandler


logger = logging.getLogger(__name__)

_REACHY_SPEECH_TOOL_MARKERS = (
    "mcp_reachy_bridge_reachy_say",
    "mcp_reachy_bridge_reachy_say_micro_utterance",
    "reachy_say",
    "reachy_say_micro_utterance",
)


def redact_secret(value: str | None) -> str | None:
    """Return a non-sensitive presence marker for a secret value."""
    if not value:
        return None
    return "<redacted>"


def _join_url(base_url: str, path: str) -> str:
    """Join a configured base URL and an API path."""
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def extract_response_text(payload: dict[str, Any]) -> str:
    """Extract assistant text from common Hermes/OpenAI-compatible response shapes."""
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()

    text = payload.get("text")
    if isinstance(text, str) and text.strip():
        return text.strip()

    choices = payload.get("choices")
    if isinstance(choices, list):
        chunks: list[str] = []
        for choice in choices:
            if not isinstance(choice, dict):
                continue
            message = choice.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str):
                    chunks.append(content)
            delta = choice.get("delta")
            if isinstance(delta, dict):
                content = delta.get("content")
                if isinstance(content, str):
                    chunks.append(content)
        joined = "".join(chunks).strip()
        if joined:
            return joined

    output = payload.get("output")
    if isinstance(output, list):
        chunks = []
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if isinstance(content, str):
                chunks.append(content)
            elif isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    part_text = part.get("text")
                    if isinstance(part_text, str):
                        chunks.append(part_text)
        joined = "".join(chunks).strip()
        if joined:
            return joined

    return ""


def response_used_reachy_speech(payload: Any) -> bool:
    """Return whether a response payload exposes a Reachy speech tool call."""
    if isinstance(payload, dict):
        for key in ("name", "tool_name", "function_name"):
            value = payload.get(key)
            if isinstance(value, str) and any(marker in value for marker in _REACHY_SPEECH_TOOL_MARKERS):
                return True
        function = payload.get("function")
        if isinstance(function, dict) and response_used_reachy_speech(function):
            return True
        return any(response_used_reachy_speech(value) for value in payload.values())
    if isinstance(payload, list):
        return any(response_used_reachy_speech(value) for value in payload)
    return False


@dataclass(frozen=True)
class BridgeListenResult:
    """Bounded listen result returned by the Reachy bridge."""

    transcript: str
    wav_bytes: bytes | None
    metadata: dict[str, Any]


class HermesClient:
    """Client for the Hermes OpenAI-compatible API."""

    def __init__(self, base_url: str, api_key: str | None, model: str, conversation_id: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.conversation_id = conversation_id

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def health(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(_join_url(self.base_url.removesuffix("/v1"), "/health"))
            response.raise_for_status()
            payload = response.json()
        return payload if isinstance(payload, dict) else {"ok": True, "payload": payload}

    async def create_response(self, text: str) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "input": text,
            "conversation": self.conversation_id,
            "store": True,
        }
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                _join_url(self.base_url, "/responses"),
                headers=self._headers(),
                json=payload,
            )
            response.raise_for_status()
            response_payload = response.json()
        if not isinstance(response_payload, dict):
            raise RuntimeError("Hermes response was not a JSON object")
        return response_payload


class MlxSttClient:
    """Client for the local MLX Gateway transcription endpoint."""

    def __init__(self, base_url: str, api_key: str | None, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            return {}
        return {"Authorization": f"Bearer {self.api_key}"}

    async def transcribe_wav(self, wav_bytes: bytes) -> str:
        if not wav_bytes:
            return ""
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                _join_url(self.base_url, "/audio/transcriptions"),
                headers=self._headers(),
                data={"model": self.model},
                files={"file": ("input.wav", wav_bytes, "audio/wav")},
            )
            response.raise_for_status()
            payload = response.json()
        if not isinstance(payload, dict):
            raise RuntimeError("MLX STT response was not a JSON object")
        text = payload.get("text")
        return text.strip() if isinstance(text, str) else ""


class ReachyBridgeClient:
    """Safety-aware HTTP client for the robot-side Reachy bridge."""

    def __init__(self, base_url: str, daemon_base_url: str, approval_token: str | None) -> None:
        self.base_url = base_url.rstrip("/")
        self.daemon_base_url = daemon_base_url.rstrip("/")
        self.approval_token = approval_token

    def _with_approval(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.approval_token:
            return {**payload, "approval_token": self.approval_token}
        return payload

    async def _get_json(self, path: str, *, timeout: float = 5.0, params: dict[str, Any] | None = None) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(_join_url(self.base_url, path), params=params)
            response.raise_for_status()
            payload = response.json()
        return payload if isinstance(payload, dict) else {"payload": payload}

    async def _post_json(self, path: str, payload: dict[str, Any], *, timeout: float = 30.0) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(_join_url(self.base_url, path), json=payload)
            response.raise_for_status()
            response_payload = response.json()
        return response_payload if isinstance(response_payload, dict) else {"payload": response_payload}

    async def health(self) -> dict[str, Any]:
        return await self._get_json("/health")

    async def diagnostics(self) -> dict[str, Any]:
        return await self._get_json("/diagnostics")

    async def wake_worker_status(self) -> dict[str, Any]:
        return await self._get_json("/wake/worker/status")

    async def daemon_state(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(_join_url(self.daemon_base_url, "/api/state/full"))
            response.raise_for_status()
            payload = response.json()
        return payload if isinstance(payload, dict) else {"payload": payload}

    async def wait_for_wake_event(self, timeout_s: float) -> dict[str, Any] | None:
        payload = await self._get_json(
            "/wake/events/next",
            timeout=timeout_s + 5.0,
            params={"timeout_s": timeout_s},
        )
        if payload.get("timeout") is True:
            return None
        event = payload.get("event")
        return event if isinstance(event, dict) else payload

    async def session_start(self, *, source: str, wake_event: dict[str, Any] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"source": source}
        if wake_event is not None:
            payload["wake_event"] = wake_event
        return await self._post_json("/session/start", self._with_approval(payload))

    async def session_end(self, *, reason: str) -> dict[str, Any]:
        return await self._post_json("/session/end", self._with_approval({"reason": reason}))

    async def say(self, text: str, *, duration_s: float = 8.0, interrupt: bool = True) -> dict[str, Any]:
        return await self._post_json(
            "/say",
            self._with_approval(
                {
                    "text": text,
                    "voice": "default",
                    "duration_s": duration_s,
                    "interrupt": interrupt,
                }
            ),
            timeout=60.0,
        )

    async def listen_utterance(self, *, max_duration_s: float = 8.0, no_speech_timeout_s: float = 3.0) -> BridgeListenResult:
        payload = await self._post_json(
            "/listen/utterance",
            self._with_approval(
                {
                    "max_duration_s": max_duration_s,
                    "no_speech_timeout_s": no_speech_timeout_s,
                    "transcribe": False,
                    "include_audio_wav_b64": False,
                    "include_trimmed_audio_wav_b64": True,
                }
            ),
            timeout=max_duration_s + no_speech_timeout_s + 30.0,
        )
        transcript = payload.get("transcript")
        wav_b64 = _first_string(
            payload,
            (
                "trimmed_audio_wav_b64",
                "audio_wav_b64",
                "wav_b64",
                "stt_audio.trimmed_audio_wav_b64",
                "stt_audio.audio_wav_b64",
            ),
        )
        wav_bytes = None
        if wav_b64:
            try:
                wav_bytes = base64.b64decode(wav_b64)
            except Exception as exc:
                logger.warning("Bridge returned invalid WAV payload metadata: %s", type(exc).__name__)
        return BridgeListenResult(
            transcript=transcript.strip() if isinstance(transcript, str) else "",
            wav_bytes=wav_bytes,
            metadata=_redact_media_payloads(payload),
        )


def _first_string(payload: dict[str, Any], paths: tuple[str, ...]) -> str | None:
    """Return the first string found at one of the dotted paths."""
    for path in paths:
        current: Any = payload
        for part in path.split("."):
            if not isinstance(current, dict):
                current = None
                break
            current = current.get(part)
        if isinstance(current, str) and current:
            return current
    return None


def _redact_media_payloads(value: Any) -> Any:
    """Redact media payload fields from a JSON-like structure."""
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            key_lower = key.lower()
            if "b64" in key_lower or "audio_wav" in key_lower or "image" in key_lower:
                redacted[key] = "<redacted-media>" if item else item
            else:
                redacted[key] = _redact_media_payloads(item)
        return redacted
    if isinstance(value, list):
        return [_redact_media_payloads(item) for item in value]
    return value


class HermesBodyHandler(ConversationHandler):
    """Headless bridge-backed body loop for Hermes."""

    USE_BRIDGE_BODY_LOOP = True

    def __init__(self, deps: ToolDependencies) -> None:
        super().__init__(
            expected_layout="mono",
            output_sample_rate=16000,
            input_sample_rate=16000,
        )
        self.deps = deps
        self.output_queue: asyncio.Queue[Any] = asyncio.Queue()
        self._stop_event = asyncio.Event()
        self._turn_lock = asyncio.Lock()
        self.hermes = HermesClient(
            config.HERMES_BASE_URL,
            config.HERMES_API_KEY,
            config.HERMES_MODEL,
            config.HERMES_CONVERSATION_ID,
        )
        self.stt = MlxSttClient(
            config.MLX_STT_BASE_URL,
            config.MLX_STACK_API_KEY,
            config.MLX_STT_MODEL,
        )
        self.bridge = ReachyBridgeClient(
            config.REACHY_BRIDGE_BASE_URL,
            config.REACHY_DAEMON_BASE_URL,
            config.JARVIS_REACHY_BRIDGE_APPROVAL_TOKEN,
        )

    def copy(self) -> "HermesBodyHandler":
        return HermesBodyHandler(self.deps)

    async def start_up(self) -> None:
        await self._emit_status("Hermes body loop starting.")
        while not self._stop_event.is_set():
            try:
                event = await self.bridge.wait_for_wake_event(timeout_s=10.0)
            except Exception as exc:
                await self._emit_status(f"Wake polling failed: {type(exc).__name__}")
                await asyncio.sleep(5.0)
                continue

            if event is None:
                continue
            await self._run_turn(wake_event=event, manual_transcript=None)

    async def shutdown(self) -> None:
        self._stop_event.set()

    async def receive(self, frame: AudioFrame) -> None:
        """Hermes body mode does not consume local realtime microphone frames."""
        _ = frame

    async def emit(self) -> HandlerOutput:
        return await wait_for_item(self.output_queue)  # type: ignore[no-any-return]

    async def apply_personality(self, profile: str | None) -> str:
        _ = profile
        return "Hermes body mode uses the configured Hermes profile."

    async def get_available_voices(self) -> list[str]:
        return ["default"]

    def get_current_voice(self) -> str:
        return "default"

    async def change_voice(self, voice: str) -> str:
        _ = voice
        return "Hermes body mode uses the Reachy bridge default voice."

    async def run_manual_turn(self, transcript: str | None = None) -> dict[str, Any]:
        """Run one supervised manual turn, optionally skipping live listening with typed text."""
        return await self._run_turn(wake_event={"manual_trigger": True, "source": "settings"}, manual_transcript=transcript)

    async def status_snapshot(self) -> dict[str, Any]:
        """Return sanitized body stack status for the settings UI."""
        results: dict[str, Any] = {
            "config": {
                "backend": "hermes",
                "hermes_base_url": config.HERMES_BASE_URL,
                "hermes_api_key": redact_secret(config.HERMES_API_KEY),
                "hermes_model": config.HERMES_MODEL,
                "hermes_conversation_id": config.HERMES_CONVERSATION_ID,
                "mlx_stt_base_url": config.MLX_STT_BASE_URL,
                "mlx_stack_api_key": redact_secret(config.MLX_STACK_API_KEY),
                "reachy_bridge_base_url": config.REACHY_BRIDGE_BASE_URL,
                "reachy_daemon_base_url": config.REACHY_DAEMON_BASE_URL,
                "bridge_approval_token": redact_secret(config.JARVIS_REACHY_BRIDGE_APPROVAL_TOKEN),
            }
        }
        checks = (
            ("hermes_health", self.hermes.health()),
            ("bridge_health", self.bridge.health()),
            ("wake_worker", self.bridge.wake_worker_status()),
            ("daemon_state", self.bridge.daemon_state()),
        )
        for name, coro in checks:
            try:
                results[name] = await coro
            except Exception as exc:
                results[name] = {"ok": False, "error": type(exc).__name__}
        return results

    async def _run_turn(self, *, wake_event: dict[str, Any], manual_transcript: str | None) -> dict[str, Any]:
        async with self._turn_lock:
            session_started = False
            transcript = (manual_transcript or "").strip()
            try:
                await self.bridge.session_start(source="manual" if manual_transcript else "wake_worker", wake_event=wake_event)
                session_started = True
                await self._emit_status("Session started.")

                if not transcript:
                    await self.bridge.say("I am listening.", duration_s=1.5, interrupt=True)
                    listen_result = await self.bridge.listen_utterance()
                    if listen_result.wav_bytes:
                        transcript = await self.stt.transcribe_wav(listen_result.wav_bytes)
                    if not transcript:
                        transcript = listen_result.transcript

                if not transcript:
                    await self.bridge.say("I did not catch that.", duration_s=2.0, interrupt=True)
                    return {"ok": False, "error": "empty_transcript"}

                await self._emit_status(f"User: {transcript}")
                hermes_response = await self.hermes.create_response(transcript)
                response_text = extract_response_text(hermes_response)
                used_reachy_speech = response_used_reachy_speech(hermes_response)

                if response_text:
                    await self._emit_status(f"Hermes: {response_text}")
                if response_text and not used_reachy_speech:
                    await self.bridge.say(response_text, duration_s=min(20.0, max(3.0, len(response_text) / 18.0)))

                return {
                    "ok": True,
                    "transcript": transcript,
                    "response_text": response_text,
                    "speech_suppressed": used_reachy_speech,
                }
            except Exception as exc:
                logger.exception("Hermes body turn failed: %s", exc)
                await self._emit_status(f"Turn failed: {type(exc).__name__}")
                return {"ok": False, "error": type(exc).__name__}
            finally:
                if session_started:
                    try:
                        await self.bridge.session_end(reason="turn_complete")
                    except Exception as exc:
                        logger.warning("Failed to end bridge session: %s", type(exc).__name__)

    async def _emit_status(self, content: str) -> None:
        await self.output_queue.put(AdditionalOutputs({"role": "assistant", "content": content}))
