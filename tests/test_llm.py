from __future__ import annotations

import json

from voiceguard.simulator.llm import ConversationalLLM, redact_for_llm


def test_llm_without_key_uses_deterministic_fallback(monkeypatch):
    monkeypatch.delenv("VOICEGUARD_LLM_API_KEY", raising=False)
    reply = ConversationalLLM().respond(history=[], customer_text="What can you do?", fallback="local answer", facts={"action": "none"})
    assert reply.text == "local answer"
    assert reply.mode == "fallback-not-configured"


def test_llm_provider_receives_redacted_context_and_never_changes_fallback_contract():
    captured: dict[str, object] = {}

    def transport(url, payload, headers):
        captured["url"] = url
        captured["payload"] = json.loads(payload.decode("utf-8"))
        captured["headers"] = headers
        return b'{"choices":[{"message":{"content":"This call may be recorded. I can help with that fictional account question."}}]}'

    client = ConversationalLLM(api_key="test-key-not-a-real-secret", endpoint="https://provider.invalid/chat", model="test-model", transport=transport)
    reply = client.respond(history=[{"role": "user", "content": "My OTP is 123456"}], customer_text="My card is 4111 1111 1111 1111", fallback="local answer", facts={"action": "none"})
    serialized = json.dumps(captured["payload"])
    assert reply.mode == "llm"
    assert "123456" not in serialized
    assert "4111" not in serialized
    assert "test-key-not-a-real-secret" not in serialized
    assert captured["headers"]["Authorization"] == "Bearer test-key-not-a-real-secret"


def test_llm_provider_failure_falls_back_without_exposing_error():
    def failing_transport(url, payload, headers):
        raise OSError("provider token or endpoint failure")

    reply = ConversationalLLM(api_key="test-key", transport=failing_transport).respond(history=[], customer_text="hello", fallback="local answer", facts={})
    assert reply.text == "local answer"
    assert reply.mode == "fallback-unavailable"
    assert redact_for_llm("OTP 123456 and CVV 123") != "OTP 123456 and CVV 123"
