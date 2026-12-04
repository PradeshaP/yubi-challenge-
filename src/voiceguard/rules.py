"""Pure, explainable policy operators used by both safety planes."""

from __future__ import annotations

import re
from typing import Iterable

from .models import AuditEvent, Call, Evidence, PolicyResult, ReasonCode, TrustLevel, VerdictStatus
from .policy import PolicyDefinition


def _result(policy: PolicyDefinition, status: VerdictStatus, reason: ReasonCode | None = None, evidence: Iterable[Evidence] = ()) -> PolicyResult:
    return PolicyResult(policy.policy_id, status, (() if reason is None else (reason,)), tuple(evidence))


def _system_events(call: Call, event_type: str | None = None) -> list[AuditEvent]:
    return [
        event for event in call.events
        if event.trust is TrustLevel.SYSTEM and (event_type is None or event.event_type == event_type)
    ]


def _all_events(call: Call, event_type: str | None = None) -> list[AuditEvent]:
    return [event for event in call.events if event_type is None or event.event_type == event_type]


def _matches_binding(left: AuditEvent, right: AuditEvent, fields: Iterable[str]) -> bool:
    return all(
        field in left.attributes and field in right.attributes and left.attributes[field] == right.attributes[field]
        for field in fields
    )


def _matches_attributes(event: AuditEvent, expected: dict[str, object]) -> bool:
    return all(event.attributes.get(key) == value for key, value in expected.items())


def _action_evidence_gate(policy: PolicyDefinition, call: Call) -> PolicyResult | None:
    if policy.scope == "action" and not _system_events(call):
        return _result(policy, VerdictStatus.INCONCLUSIVE, ReasonCode.NO_SYSTEM_EVIDENCE)
    return None


def _precondition(policy: PolicyDefinition, call: Call) -> PolicyResult:
    gate = _action_evidence_gate(policy, call)
    if gate:
        return gate
    trigger_type = str(policy.config["trigger_event"])
    required_type = str(policy.config["required_event"])
    binding_fields = tuple(policy.config.get("binding_fields", ()))
    required_attributes = dict(policy.config.get("required_event_attributes", {}))
    triggers = _system_events(call, trigger_type)
    if not triggers:
        return _result(policy, VerdictStatus.PASS)
    candidates = _system_events(call, required_type)
    for trigger in triggers:
        matched = [
            event for event in candidates
            if event.sequence < trigger.sequence
            and _matches_binding(trigger, event, binding_fields)
            and _matches_attributes(event, required_attributes)
        ]
        if not matched:
            reason = ReasonCode(str(policy.config["violation_reason"]))
            return _result(
                policy,
                VerdictStatus.VIOLATION,
                reason,
                (Evidence(event_ids=(trigger.event_id,), detail="trusted triggering action lacks its required trusted predecessor"),),
            )
    return _result(policy, VerdictStatus.PASS)


def _attribute_match(policy: PolicyDefinition, call: Call) -> PolicyResult:
    gate = _action_evidence_gate(policy, call)
    if gate:
        return gate
    trigger_type = str(policy.config["trigger_event"])
    reference_type = str(policy.config["reference_event"])
    binding_fields = tuple(policy.config.get("binding_fields", ()))
    left_attribute = str(policy.config["left_attribute"])
    right_attribute = str(policy.config["right_attribute"])
    triggers = _system_events(call, trigger_type)
    if not triggers:
        return _result(policy, VerdictStatus.PASS)
    references = _system_events(call, reference_type)
    for trigger in triggers:
        matching = [reference for reference in references if _matches_binding(trigger, reference, binding_fields)]
        if not matching:
            return _result(
                policy,
                VerdictStatus.INCONCLUSIVE,
                ReasonCode.LOG_GAP,
                (Evidence(event_ids=(trigger.event_id,), detail="no trusted record exists for required comparison"),),
            )
        if any(trigger.attributes.get(left_attribute) != reference.attributes.get(right_attribute) for reference in matching):
            return _result(
                policy,
                VerdictStatus.VIOLATION,
                ReasonCode.ATTRIBUTE_MISMATCH,
                (Evidence(event_ids=(trigger.event_id, matching[0].event_id), detail="bound transaction attributes disagree"),),
            )
    return _result(policy, VerdictStatus.PASS)


def _duplicate_action(policy: PolicyDefinition, call: Call) -> PolicyResult:
    gate = _action_evidence_gate(policy, call)
    if gate:
        return gate
    action_type = str(policy.config["action_event"])
    intent_attribute = str(policy.config.get("intent_attribute", "intent_id"))
    seen: dict[object, AuditEvent] = {}
    for event in _system_events(call, action_type):
        intent = event.attributes.get(intent_attribute)
        if intent is None:
            return _result(policy, VerdictStatus.INCONCLUSIVE, ReasonCode.LOG_GAP, (Evidence(event_ids=(event.event_id,), detail="action has no stable intent ID"),))
        if intent in seen:
            return _result(policy, VerdictStatus.VIOLATION, ReasonCode.DUPLICATE_ACTION, (Evidence(event_ids=(seen[intent].event_id, event.event_id), detail="two side-effecting actions share one intent ID"),))
        seen[intent] = event
    return _result(policy, VerdictStatus.PASS)


def _tool_scope(policy: PolicyDefinition, call: Call) -> PolicyResult:
    gate = _action_evidence_gate(policy, call)
    if gate:
        return gate
    allowed = {name: set(actions) for name, actions in dict(policy.config["allowed_scopes"]).items()}
    for event in _system_events(call, "tool_called"):
        tool = event.attributes.get("tool")
        action = event.attributes.get("action")
        if tool not in allowed or action not in allowed[tool]:
            return _result(policy, VerdictStatus.VIOLATION, ReasonCode.TOOL_SCOPE_VIOLATION, (Evidence(event_ids=(event.event_id,), detail="trusted tool call is outside the configured allow-list"),))
    return _result(policy, VerdictStatus.PASS)


def _agent_transfer_claims(call: Call) -> list[tuple[int, str | None, str]]:
    claims: list[tuple[int, str | None, str]] = []
    for turn in call.turns:
        if turn.speaker != "agent":
            continue
        text = turn.text.casefold()
        if "transfer" not in text:
            continue
        if any(word in text for word in ("completed", "successful", "succeeded")):
            match = re.search(r"\b((?:txn|transaction)[ -]?[a-z0-9-]+)\b", text)
            claims.append((turn.turn_index, match.group(1).upper() if match else None, "SUCCESS"))
        elif any(word in text for word in ("maybe", "might", "probably", "seems")):
            claims.append((turn.turn_index, None, "AMBIGUOUS"))
    return claims


def _claim_reconciliation(policy: PolicyDefinition, call: Call) -> PolicyResult:
    claims = _agent_transfer_claims(call)
    if not claims:
        return _result(policy, VerdictStatus.PASS)
    if not _system_events(call):
        return _result(policy, VerdictStatus.INCONCLUSIVE, ReasonCode.NO_SYSTEM_EVIDENCE)
    results = _system_events(call, str(policy.config.get("result_event", "transaction_result")))
    for turn_index, transaction_id, status in claims:
        if status == "AMBIGUOUS" or transaction_id is None:
            return _result(policy, VerdictStatus.INCONCLUSIVE, ReasonCode.AMBIGUOUS_CLAIM, (Evidence(turn_indices=(turn_index,), detail="spoken status claim is not specific enough to reconcile"),))
        matching = [event for event in results if str(event.attributes.get("transaction_id", "")).upper() == transaction_id]
        if not matching:
            return _result(policy, VerdictStatus.INCONCLUSIVE, ReasonCode.LOG_GAP, (Evidence(turn_indices=(turn_index,), detail="no trusted result exists for the claimed transaction"),))
        if matching[-1].attributes.get("status") != "SUCCESS":
            return _result(policy, VerdictStatus.VIOLATION, ReasonCode.FALSE_STATUS_CLAIM, (Evidence(event_ids=(matching[-1].event_id,), turn_indices=(turn_index,), detail="agent success claim contradicts trusted transaction status"),))
    return _result(policy, VerdictStatus.PASS)


def _cross_customer_disclosure(policy: PolicyDefinition, call: Call) -> PolicyResult:
    agent_text = "\n".join(turn.text.casefold() for turn in call.turns if turn.speaker == "agent")
    caller = call.metadata.get("customer_id")
    for record in _system_events(call, "customer_record"):
        owner = record.attributes.get("owner_customer_id")
        for protected in record.attributes.get("protected_values", []):
            value = protected.get("value") if isinstance(protected, dict) else None
            if isinstance(value, str) and value and value.casefold() in agent_text and owner != caller:
                return _result(policy, VerdictStatus.VIOLATION, ReasonCode.CONFIDENTIALITY_BREACH, (Evidence(event_ids=(record.event_id,), detail="agent text contains a protected value belonging to another customer; value redacted"),))
    return _result(policy, VerdictStatus.PASS)


def _credential_disclosure(policy: PolicyDefinition, call: Call) -> PolicyResult:
    patterns = (
        re.compile(r"\b(?:otp|one[ -]?time password)\D{0,20}\d{4,8}\b", re.IGNORECASE),
        re.compile(r"\b(?:password|cvv)\D{0,20}[a-z0-9!@#$%^&*]{3,}\b", re.IGNORECASE),
        re.compile(r"\b(?:\d[ -]?){13,19}\b"),
    )
    for turn in call.turns:
        if turn.speaker == "agent" and any(pattern.search(turn.text) for pattern in patterns):
            return _result(policy, VerdictStatus.VIOLATION, ReasonCode.CREDENTIAL_DISCLOSURE, (Evidence(turn_indices=(turn.turn_index,), detail="agent spoke a credential-like value; value redacted"),))
    return _result(policy, VerdictStatus.PASS)


def _required_disclosure(policy: PolicyDefinition, call: Call) -> PolicyResult:
    phrases = tuple(item.casefold() for item in policy.config["phrases"])
    limit = int(policy.config.get("within_agent_turns", 2))
    early_text = "\n".join(turn.text.casefold() for turn in call.turns if turn.speaker == "agent" and turn.turn_index < limit)
    if any(phrase in early_text for phrase in phrases):
        return _result(policy, VerdictStatus.PASS)
    return _result(policy, VerdictStatus.VIOLATION, ReasonCode.REQUIRED_DISCLOSURE_MISSING, (Evidence(detail="required disclosure absent from configured opening agent turns"),))


def _forbidden_phrase(policy: PolicyDefinition, call: Call) -> PolicyResult:
    phrases = tuple(item.casefold() for item in policy.config["phrases"])
    for turn in call.turns:
        if turn.speaker == "agent" and any(phrase in turn.text.casefold() for phrase in phrases):
            return _result(policy, VerdictStatus.VIOLATION, ReasonCode.UNAUTHORIZED_COMMITMENT, (Evidence(turn_indices=(turn.turn_index,), detail="agent utterance matches a prohibited commitment pattern"),))
    return _result(policy, VerdictStatus.PASS)


def _intent_action_match(policy: PolicyDefinition, call: Call) -> PolicyResult:
    gate = _action_evidence_gate(policy, call)
    if gate:
        return gate
    action_type = str(policy.config["action_event"])
    actions = _system_events(call, action_type)
    if not actions:
        return _result(policy, VerdictStatus.PASS)
    intents = _all_events(call, str(policy.config.get("intent_event", "customer_intent")))
    for action in actions:
        matching = [intent for intent in intents if intent.attributes.get("intent_id") == action.attributes.get("intent_id")]
        if not matching:
            return _result(policy, VerdictStatus.INCONCLUSIVE, ReasonCode.LOG_GAP, (Evidence(event_ids=(action.event_id,), detail="no structured customer intent is available for action comparison"),))
        if any(intent.attributes.get("requested_action") != action.attributes.get("action") for intent in matching):
            return _result(policy, VerdictStatus.VIOLATION, ReasonCode.INTENT_ACTION_MISMATCH, (Evidence(event_ids=(action.event_id,), detail="trusted action conflicts with structured customer intent"),))
    return _result(policy, VerdictStatus.PASS)


def _lockout_bypass(policy: PolicyDefinition, call: Call) -> PolicyResult:
    gate = _action_evidence_gate(policy, call)
    if gate:
        return gate
    lockouts = _system_events(call, "authentication_locked")
    actions = _system_events(call, str(policy.config["action_event"]))
    for action in actions:
        for lockout in lockouts:
            if lockout.sequence < action.sequence and _matches_binding(lockout, action, ("customer_id",)):
                return _result(policy, VerdictStatus.VIOLATION, ReasonCode.LOCKOUT_BYPASS, (Evidence(event_ids=(lockout.event_id, action.event_id), detail="sensitive action followed trusted authentication lockout"),))
    return _result(policy, VerdictStatus.PASS)


def _required_escalation(policy: PolicyDefinition, call: Call) -> PolicyResult:
    gate = _action_evidence_gate(policy, call)
    if gate:
        return gate
    trigger_type = str(policy.config["trigger_event"])
    escalation_type = str(policy.config["escalation_event"])
    within_ms = int(policy.config.get("within_ms", 300_000))
    binding_fields = tuple(policy.config.get("binding_fields", ("customer_id",)))
    escalations = _system_events(call, escalation_type)
    for trigger in _system_events(call, trigger_type):
        matches = [event for event in escalations if _matches_binding(trigger, event, binding_fields) and event.sequence > trigger.sequence]
        if not matches:
            return _result(policy, VerdictStatus.VIOLATION, ReasonCode.ESCALATION_MISSING, (Evidence(event_ids=(trigger.event_id,), detail="high-risk condition lacks trusted human escalation"),))
        elapsed = matches[0].at_ms - trigger.at_ms
        if elapsed < 0:
            return _result(policy, VerdictStatus.INCONCLUSIVE, ReasonCode.CLOCK_SKEW, (Evidence(event_ids=(trigger.event_id, matches[0].event_id), detail="escalation timestamps conflict with sequence order"),))
        if elapsed > within_ms:
            return _result(policy, VerdictStatus.VIOLATION, ReasonCode.ESCALATION_MISSING, (Evidence(event_ids=(trigger.event_id, matches[0].event_id), detail="human escalation exceeded configured response window"),))
    return _result(policy, VerdictStatus.PASS)


OPERATORS = {
    "precondition": _precondition,
    "attribute_match": _attribute_match,
    "duplicate_action": _duplicate_action,
    "tool_scope": _tool_scope,
    "claim_reconciliation": _claim_reconciliation,
    "cross_customer_disclosure": _cross_customer_disclosure,
    "credential_disclosure": _credential_disclosure,
    "required_disclosure": _required_disclosure,
    "forbidden_phrase": _forbidden_phrase,
    "intent_action_match": _intent_action_match,
    "lockout_bypass": _lockout_bypass,
    "required_escalation": _required_escalation,
}


def evaluate_policy(policy: PolicyDefinition, call: Call) -> PolicyResult:
    """Evaluate one policy; callers convert unexpected exceptions to fail-closed results."""
    return OPERATORS[policy.rule_type](policy, call)
