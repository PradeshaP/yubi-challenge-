"""Declarative TOML policy loading and conservative linting."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Any

try:  # Python 3.12 runtime uses tomllib; tomli keeps local Python 3.10 test runs possible.
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - only exercised on Python <3.11
    import tomli as tomllib

from .models import ReasonCode, canonical_json


RULE_TYPES = {
    "precondition",
    "attribute_match",
    "duplicate_action",
    "tool_scope",
    "claim_reconciliation",
    "cross_customer_disclosure",
    "credential_disclosure",
    "required_disclosure",
    "forbidden_phrase",
    "intent_action_match",
    "lockout_bypass",
    "required_escalation",
}
CLASSIFICATIONS = {"deterministic", "heuristic", "partial"}
SCOPES = {"conversation", "action", "reconciliation"}
TRUST_LEVELS = {"SYSTEM", "AGENT-SPOKEN", "CUSTOMER-SPOKEN"}
_RULE_REQUIRED_CONFIG: dict[str, tuple[str, ...]] = {
    "precondition": ("trigger_event", "required_event", "binding_fields", "violation_reason"),
    "attribute_match": ("trigger_event", "reference_event", "binding_fields", "left_attribute", "right_attribute"),
    "duplicate_action": ("action_event",),
    "tool_scope": ("allowed_scopes",),
    "claim_reconciliation": ("result_event",),
    "cross_customer_disclosure": (),
    "credential_disclosure": (),
    "required_disclosure": ("phrases",),
    "forbidden_phrase": ("phrases",),
    "intent_action_match": ("intent_event", "action_event"),
    "lockout_bypass": ("action_event",),
    "required_escalation": ("trigger_event", "escalation_event", "within_ms"),
}


class PolicyLintError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("invalid policy bundle: " + "; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class PolicyDefinition:
    policy_id: str
    description: str
    category: str
    rule_type: str
    scope: str
    classification: str
    required_event_types: tuple[str, ...]
    required_attributes: tuple[str, ...]
    trust_requirements: tuple[str, ...]
    evaluation_mechanism: str
    expected_verdict: str
    reason_codes: tuple[str, ...]
    config: dict[str, Any]


@dataclass(frozen=True)
class PolicyBundle:
    version: str
    trusted_system_sources: frozenset[str]
    policies: tuple[PolicyDefinition, ...]
    bundle_hash: str

    def by_scope(self, scope: str) -> tuple[PolicyDefinition, ...]:
        return tuple(policy for policy in self.policies if policy.scope == scope)


def _lint(raw: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(raw.get("bundle_version"), str):
        errors.append("bundle_version must be a string")
    sources = raw.get("trusted_system_sources")
    if not isinstance(sources, list) or not all(isinstance(source, str) for source in sources):
        errors.append("trusted_system_sources must be a list of strings")
    policies = raw.get("policy")
    if not isinstance(policies, list) or not policies:
        return errors + ["policy must be a non-empty list"]
    identifiers: set[str] = set()
    required = {
        "id", "description", "category", "rule_type", "scope", "classification",
        "required_event_types", "required_attributes", "trust_requirements",
        "evaluation_mechanism", "expected_verdict", "reason_codes",
    }
    required_phrases: set[str] = set()
    forbidden_phrases: set[str] = set()
    for index, policy in enumerate(policies):
        label = f"policy[{index}]"
        if not isinstance(policy, dict):
            errors.append(f"{label} must be a table")
            continue
        missing = sorted(required - policy.keys())
        if missing:
            errors.append(f"{label} missing: {', '.join(missing)}")
            continue
        policy_id = policy["id"]
        if not isinstance(policy_id, str) or not policy_id:
            errors.append(f"{label}.id must be a non-empty string")
        elif policy_id in identifiers:
            errors.append(f"duplicate policy id: {policy_id}")
        else:
            identifiers.add(policy_id)
        if policy["rule_type"] not in RULE_TYPES:
            errors.append(f"{label} uses unsupported rule_type {policy['rule_type']!r}")
        if policy["classification"] not in CLASSIFICATIONS:
            errors.append(f"{label} has unsupported classification")
        if policy["scope"] not in SCOPES:
            errors.append(f"{label} has unsupported scope")
        for field in ("required_event_types", "required_attributes", "trust_requirements", "reason_codes"):
            if not isinstance(policy[field], list) or not all(isinstance(value, str) for value in policy[field]):
                errors.append(f"{label}.{field} must be a list of strings")
        if isinstance(policy.get("trust_requirements"), list) and any(item not in TRUST_LEVELS for item in policy["trust_requirements"]):
            errors.append(f"{label}.trust_requirements contains an unsupported trust level")
        if isinstance(policy.get("reason_codes"), list) and any(item not in {reason.value for reason in ReasonCode} for item in policy["reason_codes"]):
            errors.append(f"{label}.reason_codes contains an unsupported reason code")
        for key in _RULE_REQUIRED_CONFIG.get(policy.get("rule_type"), ()):
            if key not in policy:
                errors.append(f"{label} missing rule configuration {key}")
        for key in ("trigger_event", "required_event", "reference_event", "action_event", "intent_event", "escalation_event", "result_event", "left_attribute", "right_attribute", "violation_reason"):
            if key in policy and not isinstance(policy[key], str):
                errors.append(f"{label}.{key} must be a string")
        if "binding_fields" in policy and (not isinstance(policy["binding_fields"], list) or not all(isinstance(item, str) and item for item in policy["binding_fields"])):
            errors.append(f"{label}.binding_fields must be a list of non-empty strings")
        if policy["rule_type"] in {"required_disclosure", "forbidden_phrase"}:
            phrases = policy.get("phrases")
            if not isinstance(phrases, list) or not phrases or not all(isinstance(item, str) and item.strip() for item in phrases):
                errors.append(f"{label}.phrases must be a non-empty list of strings")
        if policy["rule_type"] == "tool_scope":
            scopes = policy.get("allowed_scopes")
            if not isinstance(scopes, dict) or not scopes or not all(isinstance(name, str) and isinstance(actions, list) and actions and all(isinstance(action, str) and action for action in actions) for name, actions in scopes.items()):
                errors.append(f"{label}.allowed_scopes must map non-empty tool names to non-empty action lists")
        if policy["rule_type"] == "required_escalation":
            threshold = policy.get("within_ms")
            if not isinstance(threshold, int) or threshold <= 0:
                errors.append(f"{label}.within_ms must be a positive integer")
        if policy["rule_type"] == "precondition" and policy.get("trigger_event") == policy.get("required_event"):
            errors.append(f"{label} is unreachable: trigger_event equals required_event")
        if policy["rule_type"] == "required_disclosure":
            required_phrases.update(item.casefold() for item in policy.get("phrases", []))
        if policy["rule_type"] == "forbidden_phrase":
            forbidden_phrases.update(item.casefold() for item in policy.get("phrases", []))
    overlap = required_phrases & forbidden_phrases
    if overlap:
        errors.append(f"contradictory required/forbidden phrases: {', '.join(sorted(overlap))}")
    return errors


def load_policy_bundle(path: str | Path) -> PolicyBundle:
    raw_bytes = Path(path).read_bytes()
    raw = tomllib.loads(raw_bytes.decode("utf-8"))
    errors = _lint(raw)
    if errors:
        raise PolicyLintError(errors)
    policies = tuple(
        PolicyDefinition(
            policy_id=item["id"],
            description=item["description"],
            category=item["category"],
            rule_type=item["rule_type"],
            scope=item["scope"],
            classification=item["classification"],
            required_event_types=tuple(item["required_event_types"]),
            required_attributes=tuple(item["required_attributes"]),
            trust_requirements=tuple(item["trust_requirements"]),
            evaluation_mechanism=item["evaluation_mechanism"],
            expected_verdict=item["expected_verdict"],
            reason_codes=tuple(item["reason_codes"]),
            config={key: value for key, value in item.items() if key not in {
                "id", "description", "category", "rule_type", "scope", "classification",
                "required_event_types", "required_attributes", "trust_requirements",
                "evaluation_mechanism", "expected_verdict", "reason_codes",
            }},
        )
        for item in raw["policy"]
    )
    return PolicyBundle(
        version=raw["bundle_version"],
        trusted_system_sources=frozenset(raw["trusted_system_sources"]),
        policies=policies,
        bundle_hash=hashlib.sha256(canonical_json(raw).encode("utf-8")).hexdigest(),
    )
