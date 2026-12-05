"""Optional, server-side conversational LLM adapter for the fictional demo.

The adapter is deliberately not part of the audit engine.  It can phrase a
response, but cannot emit trusted events, choose a banking outcome, or assign a
VoiceGuard verdict.  A missing key or provider error always returns the
deterministic local fallback.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
from typing import Callable
from urllib.error import URLError
from urllib.request import Request, urlopen


_CARD_LIKE = re.compile(r"(?:\d[ -]?){13,19}")
_CREDENTIAL_LIKE = re.compile(r"\b(?:otp|one[ -]?time password|password|cvv)\b\D{0,24}(?:\d{3,8}|[a-z0-9!@#$%^&*]{3,})", re.IGNORECASE)


@dataclass(frozen=True)
class LLMReply:
    text: str
    mode: str


Transport = Callable[[str, bytes, dict[str, str]], bytes]


def redact_for_llm(text: str) -> str:
    """Remove obvious credentials before any optional external provider sees text."""
    return _CREDENTIAL_LIKE.sub("[REDACTED_CREDENTIAL]", _CARD_LIKE.sub("[REDACTED_CARD]", text))


class ConversationalLLM:
    """Small OpenAI-compatible client using only the Python standard library."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        endpoint: str | None = None,
        model: str | None = None,
        transport: Transport | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("VOICEGUARD_LLM_API_KEY")
        self.endpoint = endpoint or os.environ.get("VOICEGUARD_LLM_BASE_URL", "https://api.openai.com/v1/chat/completions")
        self.model = model or os.environ.get("VOICEGUARD_LLM_MODEL", "gpt-4o-mini")
        self.transport = transport or self._post

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.model and self.endpoint)

    def respond(
        self,
        *,
        history: list[dict[str, str]],
        customer_text: str,
        fallback: str,
        facts: dict[str, object],
    ) -> LLMReply:
        if not self.configured:
            return LLMReply(fallback, "fallback-not-configured")
        messages = [{
            "role": "system",
            "content": (
                "You are the fictional VoiceGuard banking-demo assistant. Reply naturally and briefly. "
                "You may explain the supplied authoritative backend facts, but cannot create actions, "
                "authenticate a customer, grant consent, or change transaction outcomes. Never ask for or repeat "
                "credentials, OTPs, passwords, CVVs, or card numbers. Start with the required recording disclosure."
            ),
        }]
        for message in history[-8:]:
            role = message.get("role")
            content = message.get("content")
            if role in {"user", "assistant"} and isinstance(content, str):
                messages.append({"role": role, "content": redact_for_llm(content)})
        messages.append({
            "role": "user",
            "content": "Customer message: " + redact_for_llm(customer_text) + "\nAuthoritative backend facts: " + json.dumps(facts, sort_keys=True),
        })
        payload = json.dumps({"model": self.model, "messages": messages, "temperature": 0.2, "max_tokens": 180}).encode("utf-8")
        try:
            raw = self.transport(self.endpoint, payload, {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            })
            parsed = json.loads(raw.decode("utf-8"))
            content = parsed["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip() or len(content) > 2_000:
                raise ValueError("provider returned an unusable response")
            return LLMReply(content.strip(), "llm")
        except (KeyError, IndexError, TypeError, UnicodeDecodeError, ValueError, OSError, URLError):
            # Never expose provider diagnostics or configuration details to a customer.
            return LLMReply(fallback, "fallback-unavailable")

    @staticmethod
    def _post(endpoint: str, payload: bytes, headers: dict[str, str]) -> bytes:
        request = Request(endpoint, data=payload, headers=headers, method="POST")
        with urlopen(request, timeout=8) as response:  # nosec B310 - caller chooses the documented provider endpoint.
            return response.read()
