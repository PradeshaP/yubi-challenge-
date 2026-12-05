"""Backend-only constructor for authoritative simulator events.

This is a capability boundary inside the demo process, not a cryptographic
signature scheme.  JSONL fixtures remain a controlled offline test path; a
browser client never receives an endpoint that accepts SYSTEM events.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .models import AuditEvent, Call, SCHEMA_VERSION, TrustLevel, Turn


@dataclass(frozen=True)
class TrustedEventAdapter:
    allowed_sources: frozenset[str]

    def system(self, event_id: str, event_type: str, sequence: int, attributes: dict[str, Any], *, source: str, at_ms: int | None = None) -> AuditEvent:
        if source not in self.allowed_sources:
            raise ValueError("internal adapter cannot emit an unapproved SYSTEM source")
        return AuditEvent(event_id, event_type, TrustLevel.SYSTEM, source, sequence, sequence * 1_000 if at_ms is None else at_ms, None, attributes)

    def customer_spoken(self, event_id: str, event_type: str, sequence: int, attributes: dict[str, Any]) -> AuditEvent:
        return AuditEvent(event_id, event_type, TrustLevel.CUSTOMER_SPOKEN, "voice-demo", sequence, sequence * 1_000, None, attributes)

    def call(self, *, tenant_id: str, call_id: str, metadata: dict[str, Any], turns: list[Turn], events: list[AuditEvent]) -> Call:
        return Call(SCHEMA_VERSION, tenant_id, call_id, metadata, tuple(sorted(turns, key=lambda item: item.turn_index)), tuple(sorted(events, key=lambda item: (item.sequence, item.event_id))))
