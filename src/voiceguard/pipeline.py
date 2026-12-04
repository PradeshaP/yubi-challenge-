"""Ledger-backed orchestration and bounded result-order restoration."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
from typing import Any

from .engine import audit_call
from .ledger import IngestDisposition, SQLiteLedger
from .models import Call, InputValidationError
from .policy import PolicyBundle


@dataclass(frozen=True)
class ProcessedDelivery:
    delivery_id: str
    source_sequence: int
    disposition: IngestDisposition
    verdict: dict[str, Any] | None
    emitted: bool


class BoundedReorderBuffer:
    """Restores source order after future parallel workers without unbounded memory."""

    def __init__(self, next_sequence: int = 1, max_buffer: int = 1_024) -> None:
        self.next_sequence = next_sequence
        self.max_buffer = max_buffer
        self._items: list[tuple[int, Any]] = []

    def push(self, sequence: int, value: Any) -> list[Any]:
        if sequence < self.next_sequence:
            return []
        if len(self._items) >= self.max_buffer and sequence != self.next_sequence:
            raise BufferError("bounded reorder buffer is full while waiting for an earlier sequence")
        heapq.heappush(self._items, (sequence, value))
        released: list[Any] = []
        while self._items and self._items[0][0] == self.next_sequence:
            _, next_value = heapq.heappop(self._items)
            released.append(next_value)
            self.next_sequence += 1
        return released


class AuditPipeline:
    def __init__(self, bundle: PolicyBundle, ledger: SQLiteLedger) -> None:
        self.bundle = bundle
        self.ledger = ledger

    def process(self, envelope: dict[str, Any]) -> ProcessedDelivery:
        delivery_id = str(envelope["delivery_id"])
        source_sequence = int(envelope["source_sequence"])
        call = Call.from_dict(envelope["call"], set(self.bundle.trusted_system_sources))
        ingestion = self.ledger.ingest(delivery_id, source_sequence, call, self.bundle)
        if ingestion.disposition is IngestDisposition.NEW:
            if not self.ledger.claim(ingestion.logical_key):
                raise RuntimeError("newly persisted call was not claimable")
            verdict = audit_call(call, self.bundle)
            self.ledger.complete(verdict)
            return ProcessedDelivery(delivery_id, source_sequence, ingestion.disposition, verdict.to_dict(), True)
        if ingestion.disposition in {IngestDisposition.DUPLICATE_DELIVERY, IngestDisposition.DUPLICATE_CALL}:
            # A crash can leave a durable PENDING call without a verdict.  The
            # source must replay its delivery; the matching payload is then
            # safely claimed and completed without storing raw PII in SQLite.
            if ingestion.verdict is None and self.ledger.claim(ingestion.logical_key):
                verdict = audit_call(call, self.bundle)
                self.ledger.complete(verdict)
                return ProcessedDelivery(delivery_id, source_sequence, ingestion.disposition, verdict.to_dict(), True)
            return ProcessedDelivery(delivery_id, source_sequence, ingestion.disposition, ingestion.verdict, False)
        return ProcessedDelivery(delivery_id, source_sequence, ingestion.disposition, None, False)

    def recover(self) -> int:
        return self.ledger.requeue_incomplete()

    def process_batch(self, envelopes: list[dict[str, Any]]) -> list[ProcessedDelivery]:
        """Process a deliberately bounded group atomically in the durable ledger."""
        with self.ledger.batch():
            return [self.process(envelope) for envelope in envelopes]
