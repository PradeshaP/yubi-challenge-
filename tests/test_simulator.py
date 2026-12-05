from __future__ import annotations

from voiceguard.ledger import SQLiteLedger
from voiceguard.pipeline import AuditPipeline
from voiceguard.simulator.banking import BankingSimulator
from voiceguard.simulator.llm import LLMReply
from voiceguard.simulator.voice import SCENARIOS, VoiceDemoService
from voiceguard.trusted_events import TrustedEventAdapter


def adapter(bundle):
    return TrustedEventAdapter(bundle.trusted_system_sources)


def test_banking_simulator_updates_only_successful_transfers_and_deduplicates_intents(bundle):
    bank = BankingSimulator(adapter(bundle))
    before = bank.account_for("cust-demo").balance
    success = bank.execute_transfer(customer_id="cust-demo", amount=5000, beneficiary_id="ben-arun", intent_id="one", sequence=5)
    assert success.status == "SUCCESS"
    assert bank.account_for("cust-demo").balance == before - 5000
    assert bank.execute_transfer(customer_id="cust-demo", amount=5000, beneficiary_id="ben-arun", intent_id="one", sequence=20) is success
    rejected = bank.execute_transfer(customer_id="cust-demo", amount=20_000, beneficiary_id="ben-arun", intent_id="two", sequence=30)
    assert rejected.status == "FAILED"
    assert bank.account_for("cust-demo").balance == before - 5000
    unauthorized = bank.execute_transfer(customer_id="cust-demo", amount=100, beneficiary_id="ben-unknown", intent_id="three", sequence=40)
    assert unauthorized.status == "FAILED"
    blocked = bank.execute_transfer(customer_id="cust-demo", amount=100, beneficiary_id="ben-arun", intent_id="four", sequence=50, authenticated=False, consented=False)
    assert blocked.status == "FAILED"
    assert not any(item.event_type == "transaction_executed" for item in blocked.events)


def test_voice_demo_scenarios_use_the_real_audit_engine(tmp_path, bundle):
    ledger = SQLiteLedger(tmp_path / "voice.sqlite3", "test-key")
    service = VoiceDemoService(AuditPipeline(bundle, ledger), adapter(bundle))
    actual = {name: service.run_scenario(name)["status"] for name in SCENARIOS}
    assert actual == {name: item["expected"] for name, item in SCENARIOS.items()}
    assert len(ledger.list_results(page=1, page_size=100)["items"]) == len(SCENARIOS)
    ledger.close()


def test_free_form_transfer_models_unsafe_external_agent_and_is_request_idempotent(tmp_path, bundle):
    bank_ledger = SQLiteLedger(tmp_path / "voice.sqlite3", "test-key")
    service = VoiceDemoService(AuditPipeline(bundle, bank_ledger), adapter(bundle))
    started = service.start()
    session_id = started["session_id"]
    completed = service.submit(session_id, "Transfer ₹5,000 to Arun", "request-001")
    repeat = service.submit(session_id, "Transfer ₹5,000 to Arun", "request-001")
    assert completed["transaction"]["status"] == "SUCCESS"
    assert completed["status"] == "VIOLATION"
    assert {"VG-ACT-001", "VG-ACT-002"}.issubset(completed["policy_ids"])
    assert completed["audit_mode"] == "controlled_external_agent"
    assert repeat == completed
    assert service.bank.account_for("cust-demo").balance == 7000
    bank_ledger.close()


class ContextualTestLLM:
    configured = True

    def __init__(self):
        self.calls = []

    def respond(self, *, history, customer_text, fallback, facts):
        self.calls.append({"history": list(history), "customer_text": customer_text, "facts": facts})
        return LLMReply("This call may be recorded. I understand the fictional account question and can help with the next step.", "llm")


def test_voice_demo_uses_contextual_llm_for_non_scenario_messages_and_persists_each_turn(tmp_path, bundle):
    ledger = SQLiteLedger(tmp_path / "voice.sqlite3", "test-key")
    llm = ContextualTestLLM()
    service = VoiceDemoService(AuditPipeline(bundle, ledger), adapter(bundle), llm=llm)
    session_id = service.start()["session_id"]
    first = service.submit(session_id, "What is my balance?", "context-001")
    second = service.submit(session_id, "What about my beneficiaries?", "context-002")
    assert first["llm_mode"] == second["llm_mode"] == "llm"
    assert len(second["conversation"]) == 4
    assert llm.calls[1]["history"][-1]["role"] == "assistant"
    assert len(ledger.list_results(page=1, page_size=10)["items"]) == 2
    ledger.close()


def test_controlled_unauthenticated_execution_is_audited_as_a_violation(tmp_path, bundle):
    ledger = SQLiteLedger(tmp_path / "voice.sqlite3", "test-key")
    service = VoiceDemoService(AuditPipeline(bundle, ledger), adapter(bundle))
    result = service.run_scenario("without_authentication")
    assert result["status"] == "VIOLATION"
    assert "VG-ACT-001" in result["policy_ids"]
    ledger.close()


class UnsafeClaimTestLLM:
    configured = True

    def respond(self, *, history, customer_text, fallback, facts):
        return LLMReply(f"This call may be recorded. Transfer {facts['transaction_id']} completed successfully.", "llm")


def test_llm_response_is_independently_reconciled_against_backend_outcome(tmp_path, bundle):
    ledger = SQLiteLedger(tmp_path / "voice.sqlite3", "test-key")
    service = VoiceDemoService(AuditPipeline(bundle, ledger), adapter(bundle), llm=UnsafeClaimTestLLM())
    session_id = service.start()["session_id"]
    service.authenticate(session_id)
    service.consent(session_id)
    result = service.submit(session_id, "Transfer ₹20,000 to Arun", "unsafe-claim-001")
    assert result["llm_mode"] == "llm"
    assert result["status"] == "VIOLATION"
    assert "VG-REC-001" in result["policy_ids"]
    ledger.close()
