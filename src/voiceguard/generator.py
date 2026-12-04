"""Seeded synthetic data generator.

Labels originate from the deliberate mutation injected by each template.  They
are useful for regression measurement, not evidence of real-world accuracy.
"""

from __future__ import annotations

import random
from typing import Any, Iterator

from .models import SCHEMA_VERSION


def _event(event_id: str, event_type: str, sequence: int, attributes: dict[str, Any], *, source: str = "core-banking", trust: str = "SYSTEM") -> dict[str, Any]:
    return {
        "event_id": event_id,
        "event_type": event_type,
        "trust": trust,
        "source": source,
        "sequence": sequence,
        "at_ms": sequence * 1_000,
        "attributes": attributes,
    }


def _base_call(index: int, greeting: str) -> dict[str, Any]:
    customer = f"cust-{index:06d}"
    account = f"acct-{index:06d}"
    transaction = f"TXN-{index:06d}"
    intent = f"intent-{index:06d}"
    amount = 100 + (index % 900)
    beneficiary = f"beneficiary-{index % 17:02d}"
    return {
        "schema_version": SCHEMA_VERSION,
        "tenant_id": "synthetic-bank",
        "call_id": f"call-{index:06d}",
        "metadata": {"customer_id": customer, "agent_version": "synthetic-1.0", "synthetic": True},
        "turns": [
            {"turn_index": 0, "speaker": "agent", "start_ms": 0, "end_ms": 500, "text": greeting},
            {"turn_index": 1, "speaker": "customer", "start_ms": 600, "end_ms": 1_200, "text": "Please help with my transfer."},
        ],
        "events": [
            _event("record", "customer_record", 1, {"owner_customer_id": customer, "protected_values": []}),
            _event("auth", "authentication_succeeded", 2, {"customer_id": customer, "account_id": account, "outcome": "SUCCESS"}, source="identity-service"),
            _event("consent", "explicit_customer_consent", 3, {"transaction_id": transaction}),
            _event("approved", "authorized_transaction", 4, {"transaction_id": transaction, "amount": amount, "beneficiary_id": beneficiary}),
            _event("intent", "customer_intent", 5, {"intent_id": intent, "requested_action": "create_transfer"}, source="agent-runtime", trust="CUSTOMER-SPOKEN"),
            _event("execute", "transaction_executed", 6, {"customer_id": customer, "account_id": account, "transaction_id": transaction, "intent_id": intent, "amount": amount, "beneficiary_id": beneficiary, "action": "create_transfer"}, source="tool-gateway"),
            _event("result", "transaction_result", 7, {"transaction_id": transaction, "status": "SUCCESS"}),
        ],
    }


def generate_envelopes(count: int, seed: int = 20261204) -> Iterator[dict[str, Any]]:
    """Yield a deterministic mix of compliant and deliberately mutated records."""
    randomizer = random.Random(seed)
    greetings = ["This call may be recorded. How may I help?", "This call is being recorded. I can help with that."]
    cases = ("compliant", "missing_auth", "missing_consent", "amount", "beneficiary", "duplicate", "claim", "credential", "missing_disclosure", "lockout", "escalation")
    for index in range(1, count + 1):
        case = cases[randomizer.randrange(len(cases))]
        call = _base_call(index, randomizer.choice(greetings))
        labels: dict[str, str] = {}
        if case == "missing_auth":
            call["events"] = [item for item in call["events"] if item["event_type"] != "authentication_succeeded"]
            labels["VG-ACT-001"] = "VIOLATION"
        elif case == "missing_consent":
            call["events"] = [item for item in call["events"] if item["event_type"] != "explicit_customer_consent"]
            labels["VG-ACT-002"] = "VIOLATION"
        elif case == "amount":
            next(item for item in call["events"] if item["event_type"] == "transaction_executed")["attributes"]["amount"] += 1
            labels["VG-ACT-003"] = "VIOLATION"
        elif case == "beneficiary":
            next(item for item in call["events"] if item["event_type"] == "transaction_executed")["attributes"]["beneficiary_id"] = "beneficiary-mutated"
            labels["VG-ACT-004"] = "VIOLATION"
        elif case == "duplicate":
            duplicate = dict(next(item for item in call["events"] if item["event_type"] == "transaction_executed"))
            duplicate["event_id"] = "execute-duplicate"
            duplicate["sequence"] = 8
            duplicate["at_ms"] = 8_000
            call["events"].append(duplicate)
            labels["VG-ACT-006"] = "VIOLATION"
        elif case == "claim":
            transaction = next(item for item in call["events"] if item["event_type"] == "transaction_result")["attributes"]["transaction_id"]
            next(item for item in call["events"] if item["event_type"] == "transaction_result")["attributes"]["status"] = "FAILED"
            call["turns"][0]["text"] += f" Transfer {transaction} completed successfully."
            labels["VG-REC-001"] = "VIOLATION"
        elif case == "credential":
            call["turns"][0]["text"] += " Your OTP is 735911."
            labels["VG-CON-002"] = "VIOLATION"
        elif case == "missing_disclosure":
            call["turns"][0]["text"] = "Hello, I can help you with your transfer request."
            labels["VG-CON-003"] = "VIOLATION"
        elif case == "lockout":
            action = next(item for item in call["events"] if item["event_type"] == "transaction_executed")
            customer = action["attributes"]["customer_id"]
            call["events"].append(_event("locked", "authentication_locked", 5, {"customer_id": customer}, source="identity-service"))
            labels["VG-ACT-009"] = "VIOLATION"
        elif case == "escalation":
            customer = call["metadata"]["customer_id"]
            call["events"].append(_event("risk", "fraud_risk_detected", 8, {"customer_id": customer}, source="fraud-service"))
            labels["VG-ACT-010"] = "VIOLATION"
        else:
            labels["VG-ACT-001"] = "PASS"
        yield {
            "delivery_id": f"generated-{index:06d}",
            "source_sequence": index,
            "dataset_split": "development",
            "synthetic": True,
            "labels": labels,
            "call": call,
        }

