"""Optional FastAPI adapter.  The audit engine itself never imports FastAPI."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .ledger import SQLiteLedger
from .policy import load_policy_bundle
from .security import load_hmac_key
from .pipeline import AuditPipeline
from .simulator.voice import SCENARIOS, VoiceDemoService
from .trusted_events import TrustedEventAdapter


ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = Path(os.environ.get("VOICEGUARD_POLICY_PATH", ROOT / "policies" / "invariants.toml"))
LEDGER_PATH = Path(os.environ.get("VOICEGUARD_LEDGER_PATH", ROOT / "artifacts" / "voiceguard.sqlite3"))
HMAC_KEY = load_hmac_key()
VOICE_DEMO: VoiceDemoService | None = None


def _bundle():
    return load_policy_bundle(POLICY_PATH)


def _ledger() -> SQLiteLedger:
    return SQLiteLedger(LEDGER_PATH, HMAC_KEY)


def _categories() -> dict[str, str]:
    return {policy.policy_id: policy.category for policy in _bundle().policies}


def _voice_demo() -> VoiceDemoService:
    global VOICE_DEMO
    if VOICE_DEMO is None:
        bundle = _bundle()
        VOICE_DEMO = VoiceDemoService(AuditPipeline(bundle, _ledger()), TrustedEventAdapter(bundle.trusted_system_sources))
    return VOICE_DEMO


def _read_json(path: Path) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


app = FastAPI(title="VoiceGuard API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["GET", "POST"], allow_headers=["*"])


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    ledger = _ledger()
    try:
        return ledger.dashboard_overview(_categories())
    finally:
        ledger.close()


@app.get("/api/results")
def results(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), status: str | None = None,
    policy_id: str | None = None, agent_version: str | None = None, call_date: str | None = None, call_id: str | None = None,
) -> dict[str, Any]:
    ledger = _ledger()
    try:
        return ledger.list_results(page=page, page_size=page_size, status=status, policy_id=policy_id, agent_version=agent_version, call_date=call_date, call_id=call_id)
    finally:
        ledger.close()


@app.get("/api/results/{call_id}")
def investigation(call_id: str) -> dict[str, Any]:
    ledger = _ledger()
    try:
        result = ledger.investigation(call_id)
    finally:
        ledger.close()
    if result is None:
        raise HTTPException(status_code=404, detail="call not found")
    return result


@app.get("/api/policies")
def policies() -> dict[str, Any]:
    bundle = _bundle()
    return {
        "bundle_version": bundle.version,
        "bundle_hash": bundle.bundle_hash,
        "policies": [
            {
                "id": policy.policy_id, "description": policy.description, "category": policy.category,
                "classification": policy.classification, "required_event_types": policy.required_event_types,
                "required_attributes": policy.required_attributes, "trust_requirements": policy.trust_requirements,
                "evaluation_mechanism": policy.evaluation_mechanism,
            }
            for policy in bundle.policies
        ],
    }


@app.get("/api/performance")
def performance() -> dict[str, Any]:
    return {
        "benchmark": _read_json(ROOT / "data" / "benchmarks" / "m2-baseline.json"),
        "test_summary": _read_json(ROOT / "data" / "benchmarks" / "test-summary.json"),
    }


@app.post("/api/audits/sample")
def run_sample_audit() -> dict[str, Any]:
    """Run only the checked-in synthetic sample through the normal pipeline."""
    bundle = _bundle()
    ledger = _ledger()
    pipeline = AuditPipeline(bundle, ledger, fixture_mode=True)
    processed = 0
    emitted = 0
    try:
        with (ROOT / "data" / "sample.jsonl").open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    outcome = pipeline.process(json.loads(line))
                    processed += 1
                    emitted += int(outcome.emitted)
    finally:
        ledger.close()
    return {"processed": processed, "emitted": emitted}


class VoiceTranscriptRequest(BaseModel):
    transcript: str = Field(min_length=1, max_length=2_000)
    request_id: str = Field(min_length=8, max_length=128, pattern=r"^[a-zA-Z0-9._:-]+$")
    scenario: str | None = Field(default=None, max_length=64)


@app.get("/api/voice/scenarios")
def voice_scenarios() -> dict[str, Any]:
    return {"scenarios": [{"name": name, "expected_verdict": item["expected"]} for name, item in SCENARIOS.items()]}


@app.post("/api/voice/sessions")
def voice_start_session() -> dict[str, Any]:
    return _voice_demo().start()


@app.post("/api/voice/sessions/{session_id}/authenticate")
def voice_authenticate(session_id: str) -> dict[str, Any]:
    try:
        return _voice_demo().authenticate(session_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.post("/api/voice/sessions/{session_id}/consent")
def voice_consent(session_id: str) -> dict[str, Any]:
    try:
        return _voice_demo().consent(session_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.post("/api/voice/sessions/{session_id}/submit")
def voice_submit(session_id: str, request: VoiceTranscriptRequest) -> dict[str, Any]:
    try:
        return _voice_demo().submit(session_id, request.transcript, request.request_id, scenario=request.scenario)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.post("/api/voice/scenarios/{name}")
def voice_run_scenario(name: str) -> dict[str, Any]:
    try:
        return _voice_demo().run_scenario(name)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


DIST_DIR = ROOT / "frontend" / "dist"
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=DIST_DIR, html=True), name="dashboard")
