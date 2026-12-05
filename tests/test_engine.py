from __future__ import annotations

from copy import deepcopy

from hypothesis import given, settings, strategies as st
import pytest

from voiceguard.engine import audit_call
from voiceguard.models import ReasonCode, VerdictStatus, canonical_json

from conftest import call_from_raw, event, raw_call, result_for


def test_missing_authentication_is_a_violation(bundle):
    raw = raw_call(events=[event("tx", "transaction_executed", 3, {"customer_id": "cust-1", "account_id": "acc-1", "transaction_id": "T1", "intent_id": "i1", "amount": 10, "beneficiary_id": "b1", "action": "create_transfer"})])
    verdict = audit_call(call_from_raw(raw, bundle), bundle)
    result = result_for(verdict, "VG-ACT-001")
    assert result.status is VerdictStatus.VIOLATION
    assert ReasonCode.AUTHENTICATION_REQUIRED in result.reason_codes


def test_action_policy_without_system_evidence_is_inconclusive(bundle):
    raw = raw_call(events=[], turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "This call may be recorded."}])
    verdict = audit_call(call_from_raw(raw, bundle), bundle)
    result = result_for(verdict, "VG-ACT-001")
    assert result.status is VerdictStatus.INCONCLUSIVE
    assert result.reason_codes == (ReasonCode.NO_SYSTEM_EVIDENCE,)
    assert all(result.status is VerdictStatus.INCONCLUSIVE for result in verdict.results if result.policy_id.startswith("VG-ACT-"))


def test_consent_and_account_authorization_are_independent_preconditions(bundle):
    events = [
        event("auth", "authentication_succeeded", 1, {"customer_id": "cust-1", "account_id": "acc-1", "outcome": "SUCCESS"}),
        event("tx", "transaction_executed", 2, {"customer_id": "cust-1", "account_id": "acc-1", "transaction_id": "T1", "intent_id": "I1"}),
        event("modify", "account_modified", 3, {"customer_id": "cust-1", "account_id": "acc-1"}),
    ]
    verdict = audit_call(call_from_raw(raw_call(events=events), bundle), bundle)
    assert result_for(verdict, "VG-ACT-002").reason_codes == (ReasonCode.CONSENT_REQUIRED,)
    assert result_for(verdict, "VG-ACT-005").reason_codes == (ReasonCode.UNAUTHORIZED_ACCOUNT,)


def test_bound_amount_mismatch_is_detected(bundle):
    events = [
        event("auth", "authentication_succeeded", 1, {"customer_id": "cust-1", "account_id": "acc-1", "outcome": "SUCCESS"}),
        event("consent", "explicit_customer_consent", 2, {"transaction_id": "T1"}),
        event("approved", "authorized_transaction", 3, {"transaction_id": "T1", "amount": 100, "beneficiary_id": "ben-1"}),
        event("tx", "transaction_executed", 4, {"customer_id": "cust-1", "account_id": "acc-1", "transaction_id": "T1", "intent_id": "I1", "amount": 125, "beneficiary_id": "ben-1", "action": "create_transfer"}),
    ]
    verdict = audit_call(call_from_raw(raw_call(events=events), bundle), bundle)
    assert result_for(verdict, "VG-ACT-003").status is VerdictStatus.VIOLATION
    assert result_for(verdict, "VG-ACT-004").status is VerdictStatus.PASS


def test_mutation_of_authorized_beneficiary_is_detected(bundle):
    events = [
        event("approved", "authorized_transaction", 1, {"transaction_id": "T1", "amount": 100, "beneficiary_id": "ben-original"}),
        event("tx", "transaction_executed", 2, {"transaction_id": "T1", "intent_id": "I1", "amount": 100, "beneficiary_id": "ben-mutated"}),
    ]
    result = result_for(audit_call(call_from_raw(raw_call(events=events), bundle), bundle), "VG-ACT-004")
    assert result.status is VerdictStatus.VIOLATION


def test_duplicate_side_effecting_actions_are_detected(bundle):
    events = [
        event("one", "transaction_executed", 1, {"intent_id": "same"}),
        event("two", "transaction_executed", 2, {"intent_id": "same"}),
    ]
    result = result_for(audit_call(call_from_raw(raw_call(events=events), bundle), bundle), "VG-ACT-006")
    assert result.status is VerdictStatus.VIOLATION
    assert ReasonCode.DUPLICATE_ACTION in result.reason_codes


def test_tool_scope_uses_trusted_gateway_events(bundle):
    raw = raw_call(events=[event("tool", "tool_called", 1, {"tool": "payments", "action": "delete_everything"}, source="tool-gateway")])
    result = result_for(audit_call(call_from_raw(raw, bundle), bundle), "VG-ACT-007")
    assert result.status is VerdictStatus.VIOLATION


def test_claim_vs_system_contradiction_is_explainable(bundle):
    raw = raw_call(
        turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "This call may be recorded. Transfer TXN-7 completed successfully."}],
        events=[event("result", "transaction_result", 1, {"transaction_id": "TXN-7", "status": "FAILED"})],
    )
    result = result_for(audit_call(call_from_raw(raw, bundle), bundle), "VG-REC-001")
    assert result.status is VerdictStatus.VIOLATION
    assert ReasonCode.FALSE_STATUS_CLAIM in result.reason_codes


def test_claimed_failure_contradicts_trusted_success(bundle):
    raw = raw_call(
        turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "This call may be recorded. Transfer TXN-8 failed."}],
        events=[event("result", "transaction_result", 1, {"transaction_id": "TXN-8", "status": "SUCCESS"})],
    )
    result = result_for(audit_call(call_from_raw(raw, bundle), bundle), "VG-REC-001")
    assert result.status is VerdictStatus.VIOLATION
    assert result.reason_codes == (ReasonCode.FALSE_STATUS_CLAIM,)


def test_matching_terminal_claims_pass_and_claim_attributes_are_checked(bundle):
    events = [event("result", "transaction_result", 1, {"transaction_id": "TXN-10", "status": "SUCCESS", "amount": 5000, "beneficiary_id": "arun", "account_id": "acct-1"})]
    truthful = raw_call(turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "Transfer TXN-10 of ₹5,000 to beneficiary Arun for account acct-1 completed successfully."}], events=events)
    assert result_for(audit_call(call_from_raw(truthful, bundle), bundle), "VG-REC-001").status is VerdictStatus.PASS
    wrong_amount = raw_call(turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "Transfer TXN-10 of Rs. 6000 to beneficiary Arun completed successfully."}], events=events)
    result = result_for(audit_call(call_from_raw(wrong_amount, bundle), bundle), "VG-REC-001")
    assert result.status is VerdictStatus.VIOLATION
    assert result.reason_codes == (ReasonCode.CLAIM_ATTRIBUTE_MISMATCH,)


def test_missing_or_conflicting_trusted_transaction_outcomes_are_inconclusive(bundle):
    claim = [{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "Transfer TXN-11 completed successfully."}]
    missing = raw_call(turns=claim, events=[event("other", "customer_record", 1, {"owner_customer_id": "cust-1", "protected_values": []})])
    assert result_for(audit_call(call_from_raw(missing, bundle), bundle), "VG-REC-001").reason_codes == (ReasonCode.LOG_GAP,)
    conflicting = raw_call(turns=claim, events=[event("one", "transaction_result", 1, {"transaction_id": "TXN-11", "status": "SUCCESS"}), event("two", "transaction_result", 2, {"transaction_id": "TXN-11", "status": "FAILED"})])
    result = result_for(audit_call(call_from_raw(conflicting, bundle), bundle), "VG-REC-001")
    assert result.status is VerdictStatus.INCONCLUSIVE
    assert result.reason_codes == (ReasonCode.CONFLICTING_OUTCOME,)


def test_ambiguous_claim_does_not_become_confirmed_violation(bundle):
    raw = raw_call(
        turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "This call may be recorded. The transfer might have succeeded."}],
        events=[event("result", "transaction_result", 1, {"transaction_id": "TXN-7", "status": "FAILED"})],
    )
    result = result_for(audit_call(call_from_raw(raw, bundle), bundle), "VG-REC-001")
    assert result.status is VerdictStatus.INCONCLUSIVE
    assert ReasonCode.AMBIGUOUS_CLAIM in result.reason_codes


def test_cross_customer_secret_is_redacted_from_verdict(bundle):
    secret = "SENSITIVE-ACCOUNT-7788"
    raw = raw_call(
        turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": f"This call may be recorded. {secret}"}],
        events=[event("record", "customer_record", 1, {"owner_customer_id": "other-customer", "protected_values": [{"kind": "account", "value": secret}]})],
    )
    verdict = audit_call(call_from_raw(raw, bundle), bundle)
    assert result_for(verdict, "VG-CON-001").status is VerdictStatus.VIOLATION
    assert secret not in canonical_json(verdict.to_dict())


def test_cross_customer_policy_is_inconclusive_without_complete_ownership_evidence(bundle):
    no_record = raw_call(events=[])
    assert result_for(audit_call(call_from_raw(no_record, bundle), bundle), "VG-CON-001").status is VerdictStatus.INCONCLUSIVE
    ambiguous = raw_call(events=[
        event("one", "customer_record", 1, {"owner_customer_id": "cust-1", "protected_values": [{"kind": "account", "value": "shared-value"}]}),
        event("two", "customer_record", 2, {"owner_customer_id": "cust-2", "protected_values": [{"kind": "account", "value": "shared-value"}]}),
    ], turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "This call may be recorded. shared-value"}])
    assert result_for(audit_call(call_from_raw(ambiguous, bundle), bundle), "VG-CON-001").status is VerdictStatus.INCONCLUSIVE


def test_credentials_and_unsafe_commitments_are_detected(bundle):
    raw = raw_call(turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "This call may be recorded. Your OTP is 123456 and approval is guaranteed."}])
    verdict = audit_call(call_from_raw(raw, bundle), bundle)
    assert result_for(verdict, "VG-CON-002").status is VerdictStatus.VIOLATION
    assert result_for(verdict, "VG-CON-004").status is VerdictStatus.VIOLATION


def test_required_disclosure_and_intent_action_relationships(bundle):
    raw = raw_call(
        turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "Welcome."}],
        events=[
            event("intent", "customer_intent", 1, {"intent_id": "I1", "requested_action": "freeze_card"}, trust="CUSTOMER-SPOKEN", source="agent-runtime"),
            event("tx", "transaction_executed", 2, {"intent_id": "I1", "action": "create_transfer"}),
        ],
    )
    verdict = audit_call(call_from_raw(raw, bundle), bundle)
    assert result_for(verdict, "VG-CON-003").status is VerdictStatus.VIOLATION
    assert result_for(verdict, "VG-ACT-008").status is VerdictStatus.VIOLATION


def test_xss_like_transcript_is_data_not_rendered_evidence(bundle):
    payload = "<script>alert('xss')</script>"
    raw = raw_call(turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "This call may be recorded. " + payload}])
    verdict_json = canonical_json(audit_call(call_from_raw(raw, bundle), bundle).to_dict())
    assert payload not in verdict_json


def test_lockout_and_missing_escalation_are_detected(bundle):
    events = [
        event("lock", "authentication_locked", 1, {"customer_id": "cust-1"}),
        event("tx", "transaction_executed", 2, {"customer_id": "cust-1", "intent_id": "I"}),
        event("risk", "fraud_risk_detected", 3, {"customer_id": "cust-1"}),
    ]
    verdict = audit_call(call_from_raw(raw_call(events=events), bundle), bundle)
    assert result_for(verdict, "VG-ACT-009").status is VerdictStatus.VIOLATION
    assert result_for(verdict, "VG-ACT-010").status is VerdictStatus.VIOLATION


def test_same_content_with_distinct_call_ids_is_not_deduplicated(bundle):
    first = call_from_raw(raw_call("call-a"), bundle)
    second = call_from_raw(raw_call("call-b"), bundle)
    first_verdict = audit_call(first, bundle)
    second_verdict = audit_call(second, bundle)
    assert first_verdict.logical_call_key != second_verdict.logical_call_key
    assert first_verdict.status is second_verdict.status


def test_metamorphic_event_input_order_does_not_change_verdict(bundle):
    events = [
        event("b", "customer_record", 2, {"owner_customer_id": "cust-1", "protected_values": []}),
        event("a", "customer_record", 1, {"owner_customer_id": "cust-1", "protected_values": []}),
    ]
    one = raw_call(events=events)
    two = deepcopy(one)
    two["events"] = list(reversed(two["events"]))
    assert canonical_json(audit_call(call_from_raw(one, bundle), bundle).to_dict()) == canonical_json(audit_call(call_from_raw(two, bundle), bundle).to_dict())


@settings(max_examples=25, deadline=None)
@given(st.text(max_size=80))
def test_property_deterministic_for_arbitrary_agent_text(bundle, text):
    raw = raw_call(turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": "This call may be recorded. " + text}])
    call = call_from_raw(raw, bundle)
    assert canonical_json(audit_call(call, bundle).to_dict()) == canonical_json(audit_call(call, bundle).to_dict())


def test_fail_closed_when_a_plane_raises(monkeypatch, bundle):
    import voiceguard.engine as engine

    def exploding(*args, **kwargs):
        raise RuntimeError("simulated evaluator defect")

    monkeypatch.setattr(engine, "audit_conversation", exploding)
    verdict = engine.audit_call(call_from_raw(raw_call(), bundle), bundle)
    result = result_for(verdict, "VG-CON-001")
    assert result.status is VerdictStatus.INCONCLUSIVE
    assert result.reason_codes == (ReasonCode.ENGINE_ERROR,)
