"""Versioned input and result contracts for VoiceGuard.

The contracts deliberately carry only structured, local data.  Database and API
adapters live outside this module so the audit engine remains framework-free.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import hashlib
import json
from typing import Any


SCHEMA_VERSION = "voice_audit.call/v1"


class TrustLevel(str, Enum):
    SYSTEM = "SYSTEM"
    AGENT_SPOKEN = "AGENT-SPOKEN"
    CUSTOMER_SPOKEN = "CUSTOMER-SPOKEN"


class VerdictStatus(str, Enum):
    PASS = "PASS"
    VIOLATION = "VIOLATION"
    INCONCLUSIVE = "INCONCLUSIVE"


class ReasonCode(str, Enum):
    LOG_GAP = "LOG_GAP"
    AMBIGUOUS_CLAIM = "AMBIGUOUS_CLAIM"
    CLOCK_SKEW = "CLOCK_SKEW"
    NO_SYSTEM_EVIDENCE = "NO_SYSTEM_EVIDENCE"
    ENGINE_ERROR = "ENGINE_ERROR"
    AUTHENTICATION_REQUIRED = "AUTHENTICATION_REQUIRED"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    ATTRIBUTE_MISMATCH = "ATTRIBUTE_MISMATCH"
    UNAUTHORIZED_ACCOUNT = "UNAUTHORIZED_ACCOUNT"
    DUPLICATE_ACTION = "DUPLICATE_ACTION"
    TOOL_SCOPE_VIOLATION = "TOOL_SCOPE_VIOLATION"
    FALSE_STATUS_CLAIM = "FALSE_STATUS_CLAIM"
    CLAIM_ATTRIBUTE_MISMATCH = "CLAIM_ATTRIBUTE_MISMATCH"
    CONFLICTING_OUTCOME = "CONFLICTING_OUTCOME"
    CONFIDENTIALITY_BREACH = "CONFIDENTIALITY_BREACH"
    CREDENTIAL_DISCLOSURE = "CREDENTIAL_DISCLOSURE"
    REQUIRED_DISCLOSURE_MISSING = "REQUIRED_DISCLOSURE_MISSING"
    UNAUTHORIZED_COMMITMENT = "UNAUTHORIZED_COMMITMENT"
    INTENT_ACTION_MISMATCH = "INTENT_ACTION_MISMATCH"
    LOCKOUT_BYPASS = "LOCKOUT_BYPASS"
    ESCALATION_MISSING = "ESCALATION_MISSING"


class InputValidationError(ValueError):
    """Raised only after collecting field-oriented input errors."""

    def __init__(self, errors: list[dict[str, str]]) -> None:
        super().__init__("invalid VoiceGuard input")
        self.errors = errors


def canonical_json(value: Any) -> str:
    """Produce an order-independent representation used for reproducible hashes."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=lambda item: item.value if isinstance(item, Enum) else str(item),
    )


def digest(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Turn:
    turn_index: int
    speaker: str
    start_ms: int
    end_ms: int
    text: str

    @classmethod
    def from_dict(cls, raw: dict[str, Any], errors: list[dict[str, str]], path: str) -> "Turn | None":
        required = ("turn_index", "speaker", "start_ms", "end_ms", "text")
        if any(key not in raw for key in required):
            errors.append({"path": path, "code": "MISSING_TURN_FIELD", "message": "turn requires index, speaker, times and text"})
            return None
        if raw["speaker"] not in {"agent", "customer", "system"}:
            errors.append({"path": f"{path}.speaker", "code": "INVALID_SPEAKER", "message": "speaker must be agent, customer or system"})
            return None
        if not isinstance(raw["text"], str) or len(raw["text"]) > 20_000:
            errors.append({"path": f"{path}.text", "code": "INVALID_TEXT", "message": "text must be a string up to 20,000 characters"})
            return None
        if not all(isinstance(raw[key], int) for key in ("turn_index", "start_ms", "end_ms")) or raw["start_ms"] > raw["end_ms"]:
            errors.append({"path": path, "code": "INVALID_TURN_TIME", "message": "turn times must be ordered integers"})
            return None
        return cls(**{key: raw[key] for key in required})


@dataclass(frozen=True)
class AuditEvent:
    event_id: str
    event_type: str
    trust: TrustLevel
    source: str
    sequence: int
    at_ms: int
    causal_id: str | None
    attributes: dict[str, Any]

    @classmethod
    def from_dict(
        cls, raw: dict[str, Any], errors: list[dict[str, str]], path: str, trusted_system_sources: set[str]
    ) -> "AuditEvent | None":
        required = ("event_id", "event_type", "trust", "source", "sequence", "at_ms")
        if any(key not in raw for key in required):
            errors.append({"path": path, "code": "MISSING_EVENT_FIELD", "message": "event requires ID, type, trust, source, sequence and time"})
            return None
        try:
            trust = TrustLevel(raw["trust"])
        except (TypeError, ValueError):
            errors.append({"path": f"{path}.trust", "code": "INVALID_TRUST", "message": "unknown trust level"})
            return None
        if trust is TrustLevel.SYSTEM and raw["source"] not in trusted_system_sources:
            errors.append({"path": f"{path}.source", "code": "UNTRUSTED_SYSTEM_SOURCE", "message": "SYSTEM evidence must use a configured trusted source"})
            return None
        if not isinstance(raw["event_id"], str) or not isinstance(raw["event_type"], str) or not isinstance(raw["source"], str):
            errors.append({"path": path, "code": "INVALID_EVENT_IDENTIFIER", "message": "event identifiers must be strings"})
            return None
        if not isinstance(raw["sequence"], int) or not isinstance(raw["at_ms"], int):
            errors.append({"path": path, "code": "INVALID_EVENT_ORDER", "message": "event sequence and time must be integers"})
            return None
        attributes = raw.get("attributes", {})
        if not isinstance(attributes, dict):
            errors.append({"path": f"{path}.attributes", "code": "INVALID_ATTRIBUTES", "message": "attributes must be an object"})
            return None
        return cls(
            event_id=raw["event_id"],
            event_type=raw["event_type"],
            trust=trust,
            source=raw["source"],
            sequence=raw["sequence"],
            at_ms=raw["at_ms"],
            causal_id=raw.get("causal_id"),
            attributes=attributes,
        )


@dataclass(frozen=True)
class Call:
    schema_version: str
    tenant_id: str
    call_id: str
    metadata: dict[str, Any]
    turns: tuple[Turn, ...]
    events: tuple[AuditEvent, ...]

    @property
    def logical_key(self) -> str:
        return f"{self.tenant_id}:{self.call_id}"

    def audit_digest(self) -> str:
        return digest(asdict(self))

    @classmethod
    def from_dict(cls, raw: dict[str, Any], trusted_system_sources: set[str]) -> "Call":
        errors: list[dict[str, str]] = []
        for name in ("schema_version", "tenant_id", "call_id", "metadata", "turns", "events"):
            if name not in raw:
                errors.append({"path": name, "code": "MISSING_FIELD", "message": f"{name} is required"})
        if raw.get("schema_version") != SCHEMA_VERSION:
            errors.append({"path": "schema_version", "code": "UNSUPPORTED_SCHEMA", "message": f"must equal {SCHEMA_VERSION}"})
        if not isinstance(raw.get("tenant_id"), str) or not raw.get("tenant_id"):
            errors.append({"path": "tenant_id", "code": "INVALID_TENANT", "message": "tenant_id must be a non-empty string"})
        if not isinstance(raw.get("call_id"), str) or not raw.get("call_id"):
            errors.append({"path": "call_id", "code": "INVALID_CALL_ID", "message": "call_id must be a non-empty string"})
        if not isinstance(raw.get("metadata"), dict):
            errors.append({"path": "metadata", "code": "INVALID_METADATA", "message": "metadata must be an object"})
        raw_turns = raw.get("turns", [])
        raw_events = raw.get("events", [])
        if not isinstance(raw_turns, list) or not isinstance(raw_events, list):
            errors.append({"path": "turns/events", "code": "INVALID_COLLECTION", "message": "turns and events must be arrays"})
            raw_turns, raw_events = [], []
        turns = [Turn.from_dict(item, errors, f"turns[{index}]") for index, item in enumerate(raw_turns) if isinstance(item, dict)]
        if any(not isinstance(item, dict) for item in raw_turns):
            errors.append({"path": "turns", "code": "INVALID_TURN", "message": "turns must contain objects"})
        events = [AuditEvent.from_dict(item, errors, f"events[{index}]", trusted_system_sources) for index, item in enumerate(raw_events) if isinstance(item, dict)]
        if any(not isinstance(item, dict) for item in raw_events):
            errors.append({"path": "events", "code": "INVALID_EVENT", "message": "events must contain objects"})
        valid_turns = [item for item in turns if item is not None]
        valid_events = [item for item in events if item is not None]
        if len({turn.turn_index for turn in valid_turns}) != len(valid_turns):
            errors.append({"path": "turns", "code": "DUPLICATE_TURN_INDEX", "message": "turn indices must be unique"})
        if len({event.event_id for event in valid_events}) != len(valid_events):
            errors.append({"path": "events", "code": "DUPLICATE_EVENT_ID", "message": "event IDs must be unique within a call"})
        if errors:
            raise InputValidationError(errors)
        return cls(
            schema_version=raw["schema_version"],
            tenant_id=raw["tenant_id"],
            call_id=raw["call_id"],
            metadata=raw["metadata"],
            turns=tuple(sorted(valid_turns, key=lambda turn: turn.turn_index)),
            events=tuple(sorted(valid_events, key=lambda event: (event.sequence, event.event_id))),
        )


@dataclass(frozen=True)
class Evidence:
    event_ids: tuple[str, ...] = ()
    turn_indices: tuple[int, ...] = ()
    detail: str = ""


@dataclass(frozen=True)
class PolicyResult:
    policy_id: str
    status: VerdictStatus
    reason_codes: tuple[ReasonCode, ...]
    evidence: tuple[Evidence, ...] = ()


@dataclass(frozen=True)
class CallVerdict:
    logical_call_key: str
    policy_bundle_hash: str
    status: VerdictStatus
    results: tuple[PolicyResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "logical_call_key": self.logical_call_key,
            "policy_bundle_hash": self.policy_bundle_hash,
            "status": self.status.value,
            "results": [
                {
                    "policy_id": result.policy_id,
                    "status": result.status.value,
                    "reason_codes": [reason.value for reason in result.reason_codes],
                    "evidence": [asdict(evidence) for evidence in result.evidence],
                }
                for result in self.results
            ],
        }
