from __future__ import annotations

import sqlite3

import pytest

from voiceguard.ledger import IngestDisposition, SQLiteLedger
from voiceguard.models import InputValidationError
from voiceguard.pipeline import AuditPipeline, BoundedReorderBuffer

from conftest import raw_call


def envelope(delivery_id: str, sequence: int, call: dict) -> dict:
    return {"delivery_id": delivery_id, "source_sequence": sequence, "call": call}


def test_sqlite_ledger_uses_wal_and_idempotent_call_identity(tmp_path, bundle):
    database = tmp_path / "ledger.sqlite3"
    pipeline = AuditPipeline(bundle, SQLiteLedger(database, "test-key"), fixture_mode=True)
    raw = raw_call("same-call")
    first = pipeline.process(envelope("delivery-1", 1, raw))
    repeat_delivery = pipeline.process(envelope("delivery-1", 1, raw))
    repeat_call = pipeline.process(envelope("delivery-2", 2, raw))
    assert first.disposition is IngestDisposition.NEW and first.emitted
    assert repeat_delivery.disposition is IngestDisposition.DUPLICATE_DELIVERY and not repeat_delivery.emitted
    assert repeat_call.disposition is IngestDisposition.DUPLICATE_CALL and not repeat_call.emitted
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert connection.execute("SELECT COUNT(*) FROM audit_results").fetchone()[0] == 1


def test_identical_content_with_different_call_id_is_not_deduplicated(tmp_path, bundle):
    pipeline = AuditPipeline(bundle, SQLiteLedger(tmp_path / "ledger.sqlite3", "test-key"), fixture_mode=True)
    first = pipeline.process(envelope("delivery-a", 1, raw_call("call-a")))
    second = pipeline.process(envelope("delivery-b", 2, raw_call("call-b")))
    assert first.emitted and second.emitted
    assert first.verdict["logical_call_key"] != second.verdict["logical_call_key"]


def test_bounded_batch_commits_multiple_calls_before_results_are_emitted(tmp_path, bundle):
    ledger = SQLiteLedger(tmp_path / "ledger.sqlite3", "test-key")
    pipeline = AuditPipeline(bundle, ledger, fixture_mode=True)
    results = pipeline.process_batch([
        envelope("delivery-a", 1, raw_call("call-a")),
        envelope("delivery-b", 2, raw_call("call-b")),
    ])
    assert [result.emitted for result in results] == [True, True]
    with sqlite3.connect(tmp_path / "ledger.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM audit_results").fetchone()[0] == 2


def test_conflicting_payload_for_same_call_id_is_not_overwritten(tmp_path, bundle):
    ledger = SQLiteLedger(tmp_path / "ledger.sqlite3", "test-key")
    pipeline = AuditPipeline(bundle, ledger, fixture_mode=True)
    first = raw_call("call-1")
    changed = raw_call("call-1")
    changed["turns"][0]["text"] = "This call may be recorded, but this is a changed payload."
    pipeline.process(envelope("delivery-1", 1, first))
    conflict = pipeline.process(envelope("delivery-2", 2, changed))
    assert conflict.disposition is IngestDisposition.CONFLICTING_PAYLOAD
    assert ledger.call_status("demo-bank:call-1") == "TERMINAL"
    with sqlite3.connect(tmp_path / "ledger.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM calls").fetchone()[0] == 1


def test_crash_recovery_requeues_running_call_and_completes_on_source_replay(tmp_path, bundle):
    database = tmp_path / "ledger.sqlite3"
    raw = raw_call("recoverable")
    first_ledger = SQLiteLedger(database, "test-key")
    from voiceguard.models import Call
    call = Call.from_dict(raw, set(bundle.trusted_system_sources))
    ingestion = first_ledger.ingest("delivery-1", 1, call, bundle)
    assert ingestion.disposition is IngestDisposition.NEW
    assert first_ledger.claim(call.logical_key)
    first_ledger.close()  # Simulated process death after durable claim, before verdict commit.
    recovered_ledger = SQLiteLedger(database, "test-key")
    assert recovered_ledger.call_status(call.logical_key) == "PENDING"
    replayed = AuditPipeline(bundle, recovered_ledger, fixture_mode=True).process(envelope("delivery-1", 1, raw))
    assert replayed.emitted
    assert recovered_ledger.call_status(call.logical_key) == "TERMINAL"


def test_ledger_never_persists_planted_secrets_or_raw_customer_id(tmp_path, bundle):
    planted_secret = "PLANTED-SUPER-SECRET-991"
    raw = raw_call(
        "private",
        turns=[{"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 1, "text": f"This call may be recorded. {planted_secret}. OTP 123456"}],
        events=[{
            "event_id": "record", "event_type": "customer_record", "trust": "SYSTEM", "source": "core-banking", "sequence": 1, "at_ms": 1,
            "attributes": {"owner_customer_id": "cust-other", "protected_values": [{"kind": "account", "value": planted_secret}]},
        }],
        customer_id="cust-raw",
    )
    ledger = SQLiteLedger(tmp_path / "ledger.sqlite3", "test-key")
    AuditPipeline(bundle, ledger, fixture_mode=True).process(envelope("delivery-1", 1, raw))
    stored = ledger.stored_text()
    assert planted_secret not in stored
    assert "cust-raw" not in stored
    assert "123456" not in stored


def test_bounded_reorder_buffer_restores_order_and_refuses_unbounded_gap():
    buffer = BoundedReorderBuffer(next_sequence=1, max_buffer=2)
    assert buffer.push(2, "two") == []
    assert buffer.push(1, "one") == ["one", "two"]
    assert buffer.push(4, "four") == []
    assert buffer.push(5, "five") == []
    with pytest.raises(BufferError):
        buffer.push(6, "six")


def test_runtime_pipeline_refuses_caller_supplied_system_events(tmp_path, bundle):
    pipeline = AuditPipeline(bundle, SQLiteLedger(tmp_path / "ledger.sqlite3", "test-key"))
    with pytest.raises(InputValidationError) as raised:
        pipeline.process(envelope("delivery-1", 1, raw_call("untrusted-runtime-input")))
    assert raised.value.errors[0]["code"] == "SYSTEM_EVENTS_REQUIRE_ADAPTER"
