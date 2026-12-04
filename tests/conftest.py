from __future__ import annotations

from pathlib import Path

import pytest

from voiceguard.models import Call
from voiceguard.policy import load_policy_bundle


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def bundle():
    return load_policy_bundle(ROOT / "policies" / "invariants.toml")


def event(event_id: str, event_type: str, sequence: int, attributes: dict | None = None, *, trust: str = "SYSTEM", source: str | None = None, at_ms: int | None = None) -> dict:
    if source is None:
        source = "core-banking" if trust == "SYSTEM" else "agent-runtime"
    return {
        "event_id": event_id,
        "event_type": event_type,
        "trust": trust,
        "source": source,
        "sequence": sequence,
        "at_ms": sequence * 1_000 if at_ms is None else at_ms,
        "attributes": attributes or {},
    }


def raw_call(call_id: str = "call-1", *, turns: list[dict] | None = None, events: list[dict] | None = None, customer_id: str = "cust-1") -> dict:
    return {
        "schema_version": "voice_audit.call/v1",
        "tenant_id": "demo-bank",
        "call_id": call_id,
        "metadata": {"customer_id": customer_id, "agent_version": "1.0"},
        "turns": turns if turns is not None else [
            {"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "This call may be recorded."}
        ],
        "events": events if events is not None else [event("rec", "customer_record", 1, {"owner_customer_id": customer_id, "protected_values": []})],
    }


def call_from_raw(raw: dict, bundle) -> Call:
    return Call.from_dict(raw, set(bundle.trusted_system_sources))


def result_for(verdict, policy_id: str):
    return next(result for result in verdict.results if result.policy_id == policy_id)
