from __future__ import annotations
# ruff: noqa: D101,D102,D103,D107
from typing import Any
from unittest.mock import MagicMock

import pytest

from reachy_hermes_body.hermes_body import (
    MlxSttClient,
    HermesBodyHandler,
    BridgeListenResult,
    redact_secret,
    extract_response_text,
    response_used_reachy_speech,
)
from reachy_hermes_body.tools.core_tools import ToolDependencies


def test_redact_secret_reports_presence_only() -> None:
    assert redact_secret(None) is None
    assert redact_secret("") is None
    assert redact_secret("secret-value") == "<redacted>"


def test_extract_response_text_from_responses_api_shapes() -> None:
    assert extract_response_text({"output_text": " hello "}) == "hello"
    assert extract_response_text({"text": "hi"}) == "hi"
    assert (
        extract_response_text(
            {
                "output": [
                    {"content": [{"type": "output_text", "text": "Hello "}]},
                    {"content": [{"type": "output_text", "text": "Sammy"}]},
                ]
            }
        )
        == "Hello Sammy"
    )


def test_response_used_reachy_speech_detects_nested_tool_call() -> None:
    payload = {"output": [{"type": "function_call", "name": "mcp_reachy_bridge_reachy_say"}]}
    assert response_used_reachy_speech(payload) is True
    assert response_used_reachy_speech({"output_text": "plain text"}) is False


@pytest.mark.asyncio
async def test_mlx_stt_posts_openai_compatible_multipart(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict[str, str]:
            return {"text": "hello jarvis"}

    class FakeClient:
        def __init__(self, timeout: float) -> None:
            self.timeout = timeout

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *_args: object) -> None:
            pass

        async def post(self, url: str, **kwargs: Any) -> FakeResponse:
            calls.append({"url": url, **kwargs})
            return FakeResponse()

    import reachy_hermes_body.hermes_body as hermes_body_mod

    monkeypatch.setattr(hermes_body_mod.httpx, "AsyncClient", FakeClient)

    client = MlxSttClient("http://mlx.test/v1", "mlx-key", "parakeet")
    result = await client.transcribe_wav(b"RIFF")

    assert result == "hello jarvis"
    assert calls[0]["url"] == "http://mlx.test/v1/audio/transcriptions"
    assert calls[0]["headers"] == {"Authorization": "Bearer mlx-key"}
    assert calls[0]["data"] == {"model": "parakeet"}
    assert calls[0]["files"]["file"] == ("input.wav", b"RIFF", "audio/wav")


class FakeBridge:
    def __init__(self) -> None:
        self.say_calls: list[str] = []
        self.session_end_calls = 0

    async def wait_for_wake_event(self, timeout_s: float) -> None:
        _ = timeout_s
        return None

    async def session_start(self, **_kwargs: Any) -> dict[str, bool]:
        return {"ok": True}

    async def session_end(self, **_kwargs: Any) -> dict[str, bool]:
        self.session_end_calls += 1
        return {"ok": True}

    async def say(self, text: str, **_kwargs: Any) -> dict[str, bool]:
        self.say_calls.append(text)
        return {"ok": True}

    async def listen_utterance(self) -> BridgeListenResult:
        return BridgeListenResult(transcript="", wav_bytes=b"RIFF", metadata={})


class FakeHermes:
    def __init__(self, payload: dict[str, Any] | Exception) -> None:
        self.payload = payload

    async def create_response(self, text: str) -> dict[str, Any]:
        assert text
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class FakeStt:
    async def transcribe_wav(self, wav_bytes: bytes) -> str:
        assert wav_bytes == b"RIFF"
        return "what time is it"


def _handler() -> HermesBodyHandler:
    deps = ToolDependencies(reachy_mini=MagicMock(), movement_manager=MagicMock())
    handler = HermesBodyHandler(deps)
    handler.bridge = FakeBridge()
    handler.stt = FakeStt()
    return handler


@pytest.mark.asyncio
async def test_manual_turn_speaks_hermes_text_and_cleans_up() -> None:
    handler = _handler()
    handler.hermes = FakeHermes({"output_text": "It is test time."})

    result = await handler.run_manual_turn("hello")

    assert result["ok"] is True
    assert handler.bridge.say_calls == ["It is test time."]
    assert handler.bridge.session_end_calls == 1


@pytest.mark.asyncio
async def test_turn_uses_mlx_stt_when_bridge_returns_audio() -> None:
    handler = _handler()
    handler.hermes = FakeHermes({"output_text": "I heard you."})

    result = await handler._run_turn(wake_event={"source": "test"}, manual_transcript=None)

    assert result["transcript"] == "what time is it"
    assert handler.bridge.say_calls[-1] == "I heard you."
    assert handler.bridge.session_end_calls == 1


@pytest.mark.asyncio
async def test_suppresses_fallback_speech_when_hermes_used_reachy_say() -> None:
    handler = _handler()
    handler.hermes = FakeHermes(
        {
            "output_text": "Already spoken.",
            "output": [{"type": "function_call", "name": "mcp_reachy_bridge_reachy_say"}],
        }
    )

    result = await handler.run_manual_turn("hello")

    assert result["speech_suppressed"] is True
    assert handler.bridge.say_calls == []
    assert handler.bridge.session_end_calls == 1


@pytest.mark.asyncio
async def test_turn_cleans_up_session_when_hermes_fails() -> None:
    handler = _handler()
    handler.hermes = FakeHermes(RuntimeError("boom"))

    result = await handler.run_manual_turn("hello")

    assert result["ok"] is False
    assert result["error"] == "RuntimeError"
    assert handler.bridge.session_end_calls == 1
