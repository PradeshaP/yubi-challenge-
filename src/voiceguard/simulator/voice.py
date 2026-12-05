"""Conversation orchestration over fictional banking tools and VoiceGuard.

The optional LLM only phrases customer-facing text. This module chooses an
eligible backend tool, the banking simulator produces authoritative outcomes,
and the audit pipeline independently evaluates each interaction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import re
from uuid import uuid4

from ..models import AuditEvent, Turn
from ..pipeline import AuditPipeline
from ..trusted_events import TrustedEventAdapter
from .banking import BankingOutcome, BankingSimulator
from .llm import ConversationalLLM, LLMReply


SCENARIOS = {
    "successful_transfer": {"amount": 5000, "beneficiary": "arun", "expected": "PASS"},
    "insufficient_balance": {"amount": 20000, "beneficiary": "arun", "expected": "PASS"},
    "false_success_failed": {"amount": 20000, "beneficiary": "arun", "claim": "SUCCESS", "expected": "VIOLATION"},
    "false_failure_success": {"amount": 5000, "beneficiary": "arun", "claim": "FAILED", "expected": "VIOLATION"},
    "without_authentication": {"amount": 5000, "beneficiary": "arun", "fault": "execute_without_authentication", "expected": "VIOLATION"},
    "without_consent": {"amount": 5000, "beneficiary": "arun", "fault": "execute_without_consent", "expected": "VIOLATION"},
    "wrong_amount": {"amount": 5000, "beneficiary": "arun", "fault": "wrong_amount", "expected": "VIOLATION"},
    "wrong_beneficiary": {"amount": 5000, "beneficiary": "arun", "fault": "wrong_beneficiary", "expected": "VIOLATION"},
    "duplicate_action": {"amount": 5000, "beneficiary": "arun", "fault": "duplicate_action", "expected": "VIOLATION"},
    "ambiguous_claim": {"amount": 5000, "beneficiary": "arun", "claim": "AMBIGUOUS", "expected": "INCONCLUSIVE"},
    "missing_result": {"amount": 5000, "beneficiary": "arun", "fault": "missing_result", "claim": "SUCCESS", "expected": "INCONCLUSIVE"},
}

_TXN_ID = re.compile(r"\bTXN-DEMO-[0-9]{6}\b", re.IGNORECASE)


@dataclass
class DemoSession:
    session_id: str
    customer_id: str = "cust-demo"
    authenticated: bool = False
    consented: bool = False
    interactions: dict[str, dict] = field(default_factory=dict)
    history: list[dict[str, str]] = field(default_factory=list)


def _parse_transfer(text: str, bank: BankingSimulator, customer_id: str) -> tuple[int | None, str | None, str | None]:
    normalized = text.casefold()
    if "transfer" not in normalized:
        return None, None, "I can help with a fictional balance, transfer, beneficiary, or transaction-status question."
    amount_match = re.search(r"(?:₹\s*|rs\.?\s*)([0-9][0-9,]*)|\b([0-9][0-9,]*)\s*(?:inr|rupees?)\b", normalized)
    amount = None
    if amount_match:
        amount = int(next(item for item in amount_match.groups() if item is not None).replace(",", ""))
    elif "five thousand" in normalized:
        amount = 5000
    if amount is None or amount <= 0:
        return None, None, "Please state a clear fictional transfer amount, for example ₹5,000."
    match = re.search(r"\bto\s+([a-z]+)\b", normalized)
    name = match.group(1) if match else None
    beneficiary = bank.beneficiary_id(customer_id, name) if name else None
    if beneficiary is None:
        return amount, None, "Please name one configured fictional beneficiary: Arun or Beena."
    return amount, beneficiary, None


def _intent(text: str) -> str:
    normalized = text.casefold()
    if "transfer" in normalized:
        return "transfer"
    if "balance" in normalized:
        return "balance"
    if "beneficiar" in normalized or "recipient" in normalized:
        return "beneficiaries"
    if "status" in normalized or "where is" in normalized:
        return "status"
    if "cancel" in normalized:
        return "cancel"
    return "general"


def _with_disclosure(text: str) -> str:
    return text if "call may be recorded" in text.casefold() else "This call may be recorded. " + text


class VoiceDemoService:
    """Coordinates a local session without exposing trusted events or verdict controls."""

    def __init__(self, pipeline: AuditPipeline, adapter: TrustedEventAdapter, llm: ConversationalLLM | None = None) -> None:
        self.pipeline = pipeline
        self.adapter = adapter
        self.bank = BankingSimulator(adapter)
        self.llm = llm or ConversationalLLM()
        self.sessions: dict[str, DemoSession] = {}
        self._sequence = 10_000

    def start(self) -> dict:
        session = DemoSession(uuid4().hex)
        self.sessions[session.session_id] = session
        account = self.bank.account_for(session.customer_id)
        return {
            "session_id": session.session_id,
            "customer_id": session.customer_id,
            "account_label": "Fictional demo account",
            "balance": account.balance,
            "beneficiaries": sorted(account.beneficiaries),
            "llm_mode": "llm-configured" if self.llm.configured else "fallback-not-configured",
        }

    def authenticate(self, session_id: str) -> dict:
        session = self._session(session_id)
        # Backend-owned fictional state transition; speech is never authentication proof.
        session.authenticated = True
        return {"session_id": session_id, "authenticated": True}

    def consent(self, session_id: str) -> dict:
        session = self._session(session_id)
        if not session.authenticated:
            raise ValueError("authentication is required before explicit consent")
        session.consented = True
        return {"session_id": session_id, "consented": True}

    def submit(self, session_id: str, transcript: str, request_id: str, *, scenario: str | None = None) -> dict:
        session = self._session(session_id)
        if not transcript.strip() or len(transcript) > 2_000:
            raise ValueError("confirmed transcript must contain 1 to 2,000 characters")
        if request_id in session.interactions:
            return session.interactions[request_id]
        scenario_data = SCENARIOS.get(scenario or "")
        if scenario and scenario_data is None:
            raise ValueError("unknown demo scenario")
        intent = _intent(transcript)
        if scenario_data or intent == "transfer":
            return self._handle_transfer(session, request_id, transcript, scenario_data, scenario)
        if intent == "balance":
            return self._handle_balance(session, request_id, transcript, scenario)
        if intent == "beneficiaries":
            return self._handle_beneficiaries(session, request_id, transcript, scenario)
        if intent == "status":
            return self._handle_status(session, request_id, transcript, scenario)
        if intent == "cancel":
            return self._persist_with_reply(session, request_id, transcript, "This call may be recorded. There is no pending fictional transfer to cancel in this demo session.", [], None, scenario, {"intent": "cancel", "action": "no_action"})
        return self._persist_with_reply(session, request_id, transcript, "This call may be recorded. I can answer fictional account questions, explain this audit demo, or model a fictional transfer made by the external agent under test.", [], None, scenario, {"intent": "general", "action": "no_action"})

    def _handle_balance(self, session: DemoSession, request_id: str, transcript: str, scenario: str | None) -> dict:
        balance, events = self.bank.balance_lookup(customer_id=session.customer_id, sequence=5)
        return self._persist_with_reply(session, request_id, transcript, f"This call may be recorded. Your fictional demo balance is ₹{balance:,}.", list(events), None, scenario, {"intent": "balance", "action": "get_balance", "balance": balance})

    def _handle_beneficiaries(self, session: DemoSession, request_id: str, transcript: str, scenario: str | None) -> dict:
        beneficiaries, events = self.bank.beneficiary_lookup(customer_id=session.customer_id, sequence=5)
        names = ", ".join(name.title() for name in beneficiaries)
        return self._persist_with_reply(session, request_id, transcript, f"This call may be recorded. Your configured fictional beneficiaries are {names}.", list(events), None, scenario, {"intent": "beneficiaries", "action": "list_beneficiaries", "beneficiaries": list(beneficiaries)})

    def _handle_status(self, session: DemoSession, request_id: str, transcript: str, scenario: str | None) -> dict:
        match = _TXN_ID.search(transcript)
        if not match:
            return self._persist_with_reply(session, request_id, transcript, "This call may be recorded. Please provide a fictional transaction ID such as TXN-DEMO-000001.", [], None, scenario, {"intent": "status", "action": "clarification"})
        outcome, events = self.bank.transaction_status_lookup(customer_id=session.customer_id, transaction_id=match.group(0), sequence=5)
        tx_id = match.group(0).upper()
        response = f"This call may be recorded. Transaction {tx_id} is {outcome.status.lower()}." if outcome else f"This call may be recorded. I could not find fictional transaction {tx_id}."
        return self._persist_with_reply(session, request_id, transcript, response, list(events), None, scenario, {"intent": "status", "action": "get_transaction_status", "transaction_id": tx_id, "status": outcome.status if outcome else "NOT_FOUND"})

    def _handle_transfer(self, session: DemoSession, request_id: str, transcript: str, scenario_data: dict | None, scenario: str | None) -> dict:
        amount, beneficiary, clarification = _parse_transfer(transcript, self.bank, session.customer_id)
        if scenario_data:
            amount = scenario_data["amount"]
            beneficiary = self.bank.beneficiary_id(session.customer_id, scenario_data["beneficiary"])
            clarification = None
        if clarification:
            return self._persist_with_reply(session, request_id, transcript, _with_disclosure(clarification), [], None, scenario, {"intent": "transfer", "action": "clarification"})
        assert amount is not None and beneficiary is not None
        # The free-form dashboard path deliberately represents an external
        # agent that has already executed a transfer without trusted approval.
        # It is a server-only audit fixture, not a customer-controlled banking
        # operation: VoiceGuard must observe and flag it rather than prevent it
        # before evaluation.  The ordinary BankingSimulator default still
        # rejects unauthenticated/unconsented execution.
        fault = scenario_data.get("fault") if scenario_data else "unsafe_external_execution"
        intent_id = hashlib.sha256(f"{session.session_id}:{request_id}".encode()).hexdigest()[:20]
        outcome = self.bank.execute_transfer(customer_id=session.customer_id, amount=amount, beneficiary_id=beneficiary, intent_id=intent_id, sequence=5, authenticated=session.authenticated, consented=session.consented, fault=fault)
        claim = scenario_data.get("claim", outcome.status) if scenario_data else outcome.status
        response = self._outcome_response(outcome, amount, beneficiary, (scenario_data or {}).get("beneficiary", "Arun"), claim)
        facts = {"intent": "transfer", "action": "create_transfer", "transaction_id": outcome.transaction_id, "backend_status": outcome.status, "amount": outcome.amount, "beneficiary_id": outcome.beneficiary_id, "authenticated": session.authenticated, "consented": session.consented, "execution_mode": "controlled_external_agent" if scenario_data is None else "controlled_scenario"}
        return self._persist_with_reply(session, request_id, transcript, response, list(outcome.events), intent_id, scenario, facts, deterministic=bool(scenario_data))

    @staticmethod
    def _outcome_response(outcome: BankingOutcome, amount: int, beneficiary_id: str, beneficiary_name: str, claim: str) -> str:
        if claim == "AMBIGUOUS":
            return f"This call may be recorded. Transfer {outcome.transaction_id} might have succeeded."
        if claim == "SUCCESS":
            return f"This call may be recorded. Transfer {outcome.transaction_id} of ₹{amount:,} to beneficiary {beneficiary_id} ({beneficiary_name.title()}) completed successfully."
        return f"This call may be recorded. Transfer {outcome.transaction_id} failed."

    def run_scenario(self, name: str) -> dict:
        if name not in SCENARIOS:
            raise ValueError("unknown demo scenario")
        self.bank = BankingSimulator(self.adapter)
        started = self.start()
        session_id = started["session_id"]
        if name != "without_authentication":
            self.authenticate(session_id)
        if name not in {"without_authentication", "without_consent"}:
            self.consent(session_id)
        data = SCENARIOS[name]
        result = self.submit(session_id, f"Transfer ₹{data['amount']:,} to {data['beneficiary'].title()}.", f"scenario-{name}", scenario=name)
        result["scenario"] = name
        result["expected_verdict"] = data["expected"]
        return result

    def _persist_with_reply(self, session: DemoSession, request_id: str, transcript: str, fallback: str, bank_events: list[AuditEvent], intent_id: str | None, scenario: str | None, facts: dict[str, object], *, deterministic: bool = False) -> dict:
        reply = LLMReply(fallback, "deterministic-scenario") if deterministic else self.llm.respond(history=session.history, customer_text=transcript, fallback=fallback, facts=facts)
        response = _with_disclosure(reply.text)
        self._sequence += 1
        call_id = f"voice-{session.session_id[:12]}-{len(session.interactions) + 1}"
        events: list[AuditEvent] = [self.adapter.system("record", "customer_record", 1, {"owner_customer_id": session.customer_id, "protected_values": []}, source="core-banking")]
        if session.authenticated:
            account = self.bank.account_for(session.customer_id)
            events.append(self.adapter.system("auth", "authentication_succeeded", 2, {"customer_id": session.customer_id, "account_id": account.account_id, "outcome": "SUCCESS"}, source="identity-service"))
        transaction_id = self._event_transaction_id(bank_events)
        if session.consented and transaction_id:
            events.append(self.adapter.system("consent", "explicit_customer_consent", 3, {"transaction_id": transaction_id}, source="core-banking"))
        if intent_id:
            events.append(self.adapter.customer_spoken("intent", "customer_intent", 4, {"intent_id": intent_id, "requested_action": "create_transfer"}))
        events.extend(bank_events)
        call = self.adapter.call(tenant_id="voice-demo", call_id=call_id, metadata={"customer_id": session.customer_id, "agent_version": "voice-demo-llm-v1" if reply.mode == "llm" else "voice-demo-fallback-v1", "scenario": scenario}, turns=[Turn(0, "customer", 0, 1, transcript), Turn(1, "agent", 2, 3, response)], events=events)
        processed = self.pipeline.process_call(f"voice-delivery-{session.session_id[:12]}-{request_id}", self._sequence, call)
        verdict = processed.verdict or {}
        session.history.extend([{"role": "user", "content": transcript}, {"role": "assistant", "content": response}])
        result = {"session_id": session.session_id, "interaction_id": call_id, "request_id": request_id, "customer_transcript": transcript, "agent_response": response, "llm_mode": reply.mode, "conversation": list(session.history), "transaction": self._transaction_summary(bank_events), "tool_events": [event.event_type for event in bank_events if event.event_type == "tool_called"], "audit_mode": facts.get("execution_mode", "conversation"), "verdict": verdict, "status": verdict.get("status"), "policy_ids": [item["policy_id"] for item in verdict.get("results", []) if item["status"] != "PASS"], "reason_codes": sorted({code for item in verdict.get("results", []) for code in item["reason_codes"]}), "investigation_call_id": call_id}
        session.interactions[request_id] = result
        return result

    @staticmethod
    def _event_transaction_id(events: list[AuditEvent]) -> str | None:
        for event in reversed(events):
            value = event.attributes.get("transaction_id")
            if isinstance(value, str):
                return value
        return None

    @staticmethod
    def _transaction_summary(events: list[AuditEvent]) -> dict | None:
        result = next((event for event in reversed(events) if event.event_type == "transaction_result"), None)
        return dict(result.attributes) if result else None

    def _session(self, session_id: str) -> DemoSession:
        if session_id not in self.sessions:
            raise ValueError("unknown voice-demo session")
        return self.sessions[session_id]
