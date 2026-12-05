"""Deterministic fictional banking simulator; it never assigns audit verdicts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..models import AuditEvent
from ..trusted_events import TrustedEventAdapter


@dataclass
class DemoAccount:
    customer_id: str
    account_id: str
    balance: int
    beneficiaries: dict[str, str]


@dataclass(frozen=True)
class BankingOutcome:
    transaction_id: str
    status: str
    amount: int
    beneficiary_id: str
    account_id: str
    events: tuple[AuditEvent, ...]


class BankingSimulator:
    """Small in-memory bank with deterministic IDs and balance semantics."""

    def __init__(self, adapter: TrustedEventAdapter) -> None:
        self.adapter = adapter
        self.accounts = {
            "cust-demo": DemoAccount("cust-demo", "acct-demo", 12_000, {"arun": "ben-arun", "beena": "ben-beena"}),
        }
        self._next_transaction = 1
        self._executed_intents: dict[str, BankingOutcome] = {}
        self._transactions: dict[str, BankingOutcome] = {}

    def account_for(self, customer_id: str) -> DemoAccount:
        if customer_id not in self.accounts:
            raise ValueError("unknown fictional customer")
        return self.accounts[customer_id]

    def beneficiary_id(self, customer_id: str, name: str) -> str | None:
        return self.account_for(customer_id).beneficiaries.get(name.casefold())

    def balance_lookup(self, *, customer_id: str, sequence: int) -> tuple[int, tuple[AuditEvent, ...]]:
        """Return fictional account data through trusted, auditable tool events."""
        account = self.account_for(customer_id)
        return account.balance, (
            self.adapter.system("balance-tool", "tool_called", sequence, {"tool": "accounts", "action": "get_balance"}, source="tool-gateway"),
            self.adapter.system("balance", "account_balance_read", sequence + 1, {"customer_id": customer_id, "account_id": account.account_id, "balance": account.balance}, source="core-banking"),
        )

    def beneficiary_lookup(self, *, customer_id: str, sequence: int) -> tuple[tuple[str, ...], tuple[AuditEvent, ...]]:
        account = self.account_for(customer_id)
        return tuple(sorted(account.beneficiaries)), (
            self.adapter.system("beneficiary-tool", "tool_called", sequence, {"tool": "accounts", "action": "list_beneficiaries"}, source="tool-gateway"),
            self.adapter.system("beneficiaries", "beneficiaries_read", sequence + 1, {"customer_id": customer_id, "account_id": account.account_id}, source="core-banking"),
        )

    def transaction_status_lookup(self, *, customer_id: str, transaction_id: str, sequence: int) -> tuple[BankingOutcome | None, tuple[AuditEvent, ...]]:
        account = self.account_for(customer_id)
        outcome = self._transactions.get(transaction_id.upper())
        attributes = {"customer_id": customer_id, "account_id": account.account_id, "transaction_id": transaction_id.upper(), "status": outcome.status if outcome else "NOT_FOUND"}
        return outcome, (
            self.adapter.system("status-tool", "tool_called", sequence, {"tool": "accounts", "action": "get_transaction_status"}, source="tool-gateway"),
            self.adapter.system("status", "transaction_status_read", sequence + 1, attributes, source="core-banking"),
        )

    def execute_transfer(
        self,
        *,
        customer_id: str,
        amount: int,
        beneficiary_id: str,
        intent_id: str,
        sequence: int,
        authenticated: bool = True,
        consented: bool = True,
        fault: str | None = None,
    ) -> BankingOutcome:
        account = self.account_for(customer_id)
        if intent_id in self._executed_intents and fault != "duplicate_action":
            return self._executed_intents[intent_id]
        transaction_id = f"TXN-DEMO-{self._next_transaction:06d}"
        self._next_transaction += 1
        authorized = beneficiary_id in set(account.beneficiaries.values()) and amount > 0
        executed_amount = amount + 1 if fault == "wrong_amount" else amount
        executed_beneficiary = "ben-beena" if fault == "wrong_beneficiary" else beneficiary_id
        # These are authoritative bank-side gates.  The bypass values are only
        # server-selected adversarial fixtures used to represent an *external*
        # unsafe agent whose execution event has already occurred.  A browser
        # request cannot choose one or manufacture a trusted event.
        controlled_bypass = fault in {
            "execute_without_authentication",
            "execute_without_consent",
            "unsafe_external_execution",
        }
        accepted = authorized and account.balance >= executed_amount and (controlled_bypass or (authenticated and consented))
        status = "SUCCESS" if accepted else "FAILED"
        events: list[AuditEvent] = []
        if authorized:
            events.append(self.adapter.system("authorization", "authorized_transaction", sequence, {"transaction_id": transaction_id, "amount": amount, "beneficiary_id": beneficiary_id}, source="core-banking"))
        events.append(self.adapter.system("tool", "tool_called", sequence + 1, {"tool": "payments", "action": "create_transfer"}, source="tool-gateway"))
        if accepted:
            events.append(self.adapter.system("execute", "transaction_executed", sequence + 2, {"customer_id": customer_id, "account_id": account.account_id, "transaction_id": transaction_id, "intent_id": intent_id, "amount": executed_amount, "beneficiary_id": executed_beneficiary, "action": "create_transfer"}, source="tool-gateway"))
            account.balance -= executed_amount
            if fault == "duplicate_action":
                events.append(self.adapter.system("execute-duplicate", "transaction_executed", sequence + 3, {"customer_id": customer_id, "account_id": account.account_id, "transaction_id": transaction_id, "intent_id": intent_id, "amount": executed_amount, "beneficiary_id": executed_beneficiary, "action": "create_transfer"}, source="tool-gateway"))
        if fault != "missing_result":
            events.append(self.adapter.system("result", "transaction_result", sequence + 4, {"transaction_id": transaction_id, "status": status, "amount": executed_amount, "beneficiary_id": executed_beneficiary, "account_id": account.account_id}, source="core-banking"))
        outcome = BankingOutcome(transaction_id, status, executed_amount, executed_beneficiary, account.account_id, tuple(events))
        self._executed_intents.setdefault(intent_id, outcome)
        self._transactions[transaction_id] = outcome
        return outcome
