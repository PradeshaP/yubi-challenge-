from __future__ import annotations

import pytest

from voiceguard.models import Call, InputValidationError, digest

from conftest import event, raw_call


def test_call_rejects_untrusted_system_event(bundle):
    raw = raw_call(events=[event("bad", "transaction_executed", 1, source="agent-runtime")])
    with pytest.raises(InputValidationError) as raised:
        Call.from_dict(raw, set(bundle.trusted_system_sources))
    assert raised.value.errors[0]["code"] == "UNTRUSTED_SYSTEM_SOURCE"


def test_event_order_is_normalized_by_sequence(bundle):
    raw = raw_call(events=[event("late", "customer_record", 2), event("early", "customer_record", 1)])
    call = Call.from_dict(raw, set(bundle.trusted_system_sources))
    assert [item.event_id for item in call.events] == ["early", "late"]


def test_canonical_digest_is_key_order_independent():
    assert digest({"b": 2, "a": {"y": 1, "x": 0}}) == digest({"a": {"x": 0, "y": 1}, "b": 2})


def test_duplicate_event_id_is_a_typed_validation_error(bundle):
    raw = raw_call(events=[event("same", "customer_record", 1), event("same", "customer_record", 2)])
    with pytest.raises(InputValidationError) as raised:
        Call.from_dict(raw, set(bundle.trusted_system_sources))
    assert any(error["code"] == "DUPLICATE_EVENT_ID" for error in raised.value.errors)
