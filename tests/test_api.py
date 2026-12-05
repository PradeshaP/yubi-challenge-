from __future__ import annotations

from fastapi.testclient import TestClient

from voiceguard.ledger import SQLiteLedger
from voiceguard.pipeline import AuditPipeline

from conftest import raw_call


def test_api_exposes_real_ledger_data_and_safe_investigation(tmp_path, bundle, monkeypatch):
    import voiceguard.api as api

    database = tmp_path / "api.sqlite3"
    ledger = SQLiteLedger(database, "test-key")
    AuditPipeline(bundle, ledger, fixture_mode=True).process({"delivery_id": "api-1", "source_sequence": 1, "call": raw_call("api-call")})
    ledger.close()
    monkeypatch.setattr(api, "LEDGER_PATH", database)
    client = TestClient(api.app)
    assert client.get("/health").json() == {"status": "ok"}
    overview = client.get("/api/overview").json()
    assert overview["total_calls"] == 1
    listing = client.get("/api/results?call_id=api-call").json()
    assert listing["total"] == 1
    investigation = client.get("/api/results/api-call").json()
    assert investigation["call"]["call_id"] == "api-call"
    assert client.get("/api/results/no-such-call").status_code == 404


def test_api_policy_catalogue_is_read_only_and_machine_derived():
    import voiceguard.api as api

    client = TestClient(api.app)
    response = client.get("/api/policies")
    assert response.status_code == 200
    assert len(response.json()["policies"]) == 15
    assert client.post("/api/policies").status_code == 405


def test_api_sample_audit_persists_real_results_and_is_idempotent(tmp_path, monkeypatch):
    """The dashboard action must use the normal pipeline, not mock response data."""
    import voiceguard.api as api

    database = tmp_path / "sample.sqlite3"
    monkeypatch.setattr(api, "LEDGER_PATH", database)
    client = TestClient(api.app)

    first = client.post("/api/audits/sample")
    assert first.status_code == 200
    assert first.json() == {"processed": 2, "emitted": 2}
    assert client.get("/api/overview").json()["total_calls"] == 2

    listing = client.get("/api/results?page=1&page_size=1")
    assert listing.status_code == 200
    assert listing.json()["total"] == 2
    assert len(listing.json()["items"]) == 1
    statuses = {item["status"] for item in client.get("/api/results?page=1&page_size=20").json()["items"]}
    assert statuses == {"PASS", "VIOLATION"}

    repeat = client.post("/api/audits/sample")
    assert repeat.status_code == 200
    assert repeat.json() == {"processed": 2, "emitted": 0}


def test_voice_demo_api_keeps_trusted_events_on_the_backend(tmp_path, monkeypatch, bundle):
    import voiceguard.api as api

    monkeypatch.setattr(api, "LEDGER_PATH", tmp_path / "voice.sqlite3")
    monkeypatch.setattr(api, "VOICE_DEMO", None)
    client = TestClient(api.app)
    session = client.post("/api/voice/sessions").json()
    session_id = session["session_id"]
    result = client.post(f"/api/voice/sessions/{session_id}/submit", json={"transcript": "Transfer ₹5,000 to Arun", "request_id": "voice-request-001"})
    assert result.status_code == 200
    body = result.json()
    assert body["transaction"]["status"] == "SUCCESS"
    assert body["status"] == "VIOLATION"
    assert {"VG-ACT-001", "VG-ACT-002"}.issubset(body["policy_ids"])
    assert body["audit_mode"] == "controlled_external_agent"
    assert client.post(f"/api/voice/sessions/{session_id}/submit", json={"transcript": "Transfer ₹5,000 to Arun", "request_id": "voice-request-001"}).json() == body
    assert client.post("/api/voice/scenarios/false_failure_success").json()["status"] == "VIOLATION"
