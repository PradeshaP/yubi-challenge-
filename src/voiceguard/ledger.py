"""Durable ledger abstraction and SQLite WAL implementation.

The auditor's core only depends on this small interface.  SQLite is deliberately
the mandatory path; a later PostgreSQL adapter can preserve the same semantics.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from enum import Enum
import hmac
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Iterator, Protocol

from . import ENGINE_VERSION
from .models import Call, CallVerdict, canonical_json
from .policy import PolicyBundle


class IngestDisposition(str, Enum):
    NEW = "NEW"
    DUPLICATE_DELIVERY = "DUPLICATE_DELIVERY"
    DUPLICATE_CALL = "DUPLICATE_CALL"
    CONFLICTING_PAYLOAD = "CONFLICTING_PAYLOAD"


@dataclass(frozen=True)
class IngestResult:
    disposition: IngestDisposition
    logical_key: str
    verdict: dict[str, Any] | None = None


class Ledger(Protocol):
    def ingest(self, delivery_id: str, source_sequence: int, call: Call, bundle: PolicyBundle) -> IngestResult: ...
    def claim(self, logical_key: str) -> bool: ...
    def complete(self, verdict: CallVerdict) -> None: ...
    def requeue_incomplete(self) -> int: ...
    def get_verdict(self, logical_key: str) -> dict[str, Any] | None: ...


_SENSITIVE_KEY = re.compile(r"(?:customer|account|transaction|beneficiary|card|otp|password|cvv|credential|secret|token)", re.IGNORECASE)
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_OTP = re.compile(r"\b(?:otp|one[ -]?time password)\D{0,20}\d{4,8}\b", re.IGNORECASE)
_PASSWORD = re.compile(r"\b(?:password|cvv)\D{0,20}\S+", re.IGNORECASE)


class StorageSanitizer:
    """Masks raw credential text and HMACs structured protected values before storage."""

    def __init__(self, hmac_key: str) -> None:
        if not hmac_key:
            raise ValueError("an HMAC key is required for deterministic protected-value storage")
        self._key = hmac_key.encode("utf-8")

    def fingerprint(self, value: Any) -> str:
        payload = canonical_json(value).encode("utf-8")
        return hmac.new(self._key, payload, hashlib.sha256).hexdigest()

    def redact_text(self, text: str, protected_values: set[str]) -> str:
        redacted = text
        for value in sorted(protected_values, key=len, reverse=True):
            if value:
                redacted = redacted.replace(value, "[REDACTED-PROTECTED]")
        redacted = _CARD.sub("[REDACTED-CARD]", redacted)
        redacted = _OTP.sub("[REDACTED-OTP]", redacted)
        return _PASSWORD.sub("[REDACTED-CREDENTIAL]", redacted)

    def sanitize_attributes(self, value: Any, key: str | None = None) -> Any:
        if key == "protected_values" and isinstance(value, list):
            sanitized: list[Any] = []
            for item in value:
                if isinstance(item, dict):
                    copy = {name: self.sanitize_attributes(item_value, name) for name, item_value in item.items() if name != "value"}
                    if "value" in item:
                        copy["value_hmac"] = self.fingerprint(item["value"])
                    sanitized.append(copy)
                else:
                    sanitized.append({"value_hmac": self.fingerprint(item)})
            return sanitized
        if isinstance(value, dict):
            return {name: self.sanitize_attributes(item, name) for name, item in value.items()}
        if isinstance(value, list):
            return [self.sanitize_attributes(item, key) for item in value]
        if key and _SENSITIVE_KEY.search(key):
            return {"hmac": self.fingerprint(value)}
        return value

    def sanitize_call(self, call: Call) -> dict[str, Any]:
        protected_values: set[str] = set()
        for event in call.events:
            if event.event_type == "customer_record":
                for item in event.attributes.get("protected_values", []):
                    if isinstance(item, dict) and isinstance(item.get("value"), str):
                        protected_values.add(item["value"])
        return {
            "schema_version": call.schema_version,
            "tenant_id": call.tenant_id,
            "call_id": call.call_id,
            "metadata": self.sanitize_attributes(call.metadata),
            "turns": [
                {
                    "turn_index": turn.turn_index,
                    "speaker": turn.speaker,
                    "start_ms": turn.start_ms,
                    "end_ms": turn.end_ms,
                    "text": self.redact_text(turn.text, protected_values),
                }
                for turn in call.turns
            ],
            "events": [
                {
                    "event_id": event.event_id,
                    "event_type": event.event_type,
                    "trust": event.trust.value,
                    "source": event.source,
                    "sequence": event.sequence,
                    "at_ms": event.at_ms,
                    "causal_id": event.causal_id,
                    "attributes": self.sanitize_attributes(event.attributes),
                }
                for event in call.events
            ],
        }


class SQLiteLedger:
    """SQLite WAL ledger with deterministic crash recovery and idempotency rules.

    SQLite has one writer.  The transaction boundary is deliberately narrow and
    evaluation happens outside it; a restart requeues RUNNING work safely.
    """

    def __init__(self, path: str | Path, hmac_key: str = "voiceguard-development-key") -> None:
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._sanitizer = StorageSanitizer(hmac_key)
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA synchronous=FULL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        self._create_schema()
        self.requeue_incomplete()

    def close(self) -> None:
        self._connection.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            outer_transaction = self._connection.in_transaction
            if not outer_transaction:
                self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield self._connection
            except Exception:
                if not outer_transaction:
                    self._connection.execute("ROLLBACK")
                raise
            else:
                if not outer_transaction:
                    self._connection.execute("COMMIT")

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Atomically persist a bounded group before its source is acknowledged.

        Batching reduces full-durability fsync overhead.  If the process fails
        before commit, none of the batch is acknowledged and the source may
        replay it; if it fails after commit, duplicate delivery is idempotent.
        """
        with self._transaction():
            yield

    def _create_schema(self) -> None:
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS policy_versions (
                policy_hash TEXT PRIMARY KEY,
                version TEXT NOT NULL,
                stored_bundle_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS calls (
                logical_key TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                call_id TEXT NOT NULL,
                input_hash TEXT NOT NULL,
                policy_hash TEXT NOT NULL REFERENCES policy_versions(policy_hash),
                first_sequence INTEGER NOT NULL,
                processing_status TEXT NOT NULL CHECK(processing_status IN ('PENDING','RUNNING','TERMINAL')),
                sanitized_call_json TEXT NOT NULL,
                engine_version TEXT NOT NULL,
                agent_version TEXT,
                call_date TEXT
            );
            CREATE TABLE IF NOT EXISTS normalized_events (
                logical_key TEXT NOT NULL REFERENCES calls(logical_key),
                event_id TEXT NOT NULL,
                event_sequence INTEGER NOT NULL,
                event_hash TEXT NOT NULL,
                sanitized_event_json TEXT NOT NULL,
                PRIMARY KEY(logical_key, event_id)
            );
            CREATE TABLE IF NOT EXISTS deliveries (
                delivery_id TEXT PRIMARY KEY,
                logical_key TEXT NOT NULL,
                input_hash TEXT NOT NULL,
                source_sequence INTEGER NOT NULL,
                disposition TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_results (
                logical_key TEXT PRIMARY KEY REFERENCES calls(logical_key),
                verdict_status TEXT NOT NULL,
                verdict_hash TEXT NOT NULL,
                verdict_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_calls_processing ON calls(processing_status, first_sequence);
            CREATE INDEX IF NOT EXISTS idx_events_order ON normalized_events(logical_key, event_sequence);
            """
        )
        existing_columns = {row[1] for row in self._connection.execute("PRAGMA table_info(calls)").fetchall()}
        if "agent_version" not in existing_columns:
            self._connection.execute("ALTER TABLE calls ADD COLUMN agent_version TEXT")
        if "call_date" not in existing_columns:
            self._connection.execute("ALTER TABLE calls ADD COLUMN call_date TEXT")

    def _store_policy(self, connection: sqlite3.Connection, bundle: PolicyBundle) -> None:
        catalogue = [asdict(policy) for policy in bundle.policies]
        connection.execute(
            "INSERT OR IGNORE INTO policy_versions(policy_hash, version, stored_bundle_json) VALUES (?, ?, ?)",
            (bundle.bundle_hash, bundle.version, canonical_json(catalogue)),
        )

    def ingest(self, delivery_id: str, source_sequence: int, call: Call, bundle: PolicyBundle) -> IngestResult:
        logical_key = call.logical_key
        input_hash = call.audit_digest()
        sanitized = self._sanitizer.sanitize_call(call)
        with self._transaction() as connection:
            self._store_policy(connection, bundle)
            prior_delivery = connection.execute("SELECT logical_key, input_hash FROM deliveries WHERE delivery_id=?", (delivery_id,)).fetchone()
            if prior_delivery:
                if prior_delivery["logical_key"] == logical_key and prior_delivery["input_hash"] == input_hash:
                    return IngestResult(IngestDisposition.DUPLICATE_DELIVERY, logical_key, self.get_verdict(logical_key))
                return IngestResult(IngestDisposition.CONFLICTING_PAYLOAD, logical_key)
            existing = connection.execute("SELECT input_hash FROM calls WHERE logical_key=?", (logical_key,)).fetchone()
            if existing:
                disposition = IngestDisposition.DUPLICATE_CALL if existing["input_hash"] == input_hash else IngestDisposition.CONFLICTING_PAYLOAD
                connection.execute(
                    "INSERT INTO deliveries(delivery_id, logical_key, input_hash, source_sequence, disposition) VALUES (?, ?, ?, ?, ?)",
                    (delivery_id, logical_key, input_hash, source_sequence, disposition.value),
                )
                return IngestResult(disposition, logical_key, self.get_verdict(logical_key) if disposition is IngestDisposition.DUPLICATE_CALL else None)
            connection.execute(
                """INSERT INTO calls(logical_key, tenant_id, call_id, input_hash, policy_hash, first_sequence, processing_status, sanitized_call_json, engine_version, agent_version, call_date)
                   VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?)""",
                (logical_key, call.tenant_id, call.call_id, input_hash, bundle.bundle_hash, source_sequence, canonical_json(sanitized), ENGINE_VERSION, call.metadata.get("agent_version"), call.metadata.get("call_date")),
            )
            for event in sanitized["events"]:
                connection.execute(
                    "INSERT INTO normalized_events(logical_key, event_id, event_sequence, event_hash, sanitized_event_json) VALUES (?, ?, ?, ?, ?)",
                    (logical_key, event["event_id"], event["sequence"], self._sanitizer.fingerprint(event), canonical_json(event)),
                )
            connection.execute(
                "INSERT INTO deliveries(delivery_id, logical_key, input_hash, source_sequence, disposition) VALUES (?, ?, ?, ?, ?)",
                (delivery_id, logical_key, input_hash, source_sequence, IngestDisposition.NEW.value),
            )
        return IngestResult(IngestDisposition.NEW, logical_key)

    def claim(self, logical_key: str) -> bool:
        with self._transaction() as connection:
            updated = connection.execute(
                "UPDATE calls SET processing_status='RUNNING' WHERE logical_key=? AND processing_status='PENDING'", (logical_key,)
            ).rowcount
        return updated == 1

    def complete(self, verdict: CallVerdict) -> None:
        payload = verdict.to_dict()
        with self._transaction() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO audit_results(logical_key, verdict_status, verdict_hash, verdict_json) VALUES (?, ?, ?, ?)",
                (verdict.logical_call_key, verdict.status.value, hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest(), canonical_json(payload)),
            )
            connection.execute("UPDATE calls SET processing_status='TERMINAL' WHERE logical_key=?", (verdict.logical_call_key,))

    def get_verdict(self, logical_key: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT verdict_json FROM audit_results WHERE logical_key=?", (logical_key,)).fetchone()
        return json.loads(row["verdict_json"]) if row else None

    def requeue_incomplete(self) -> int:
        with self._transaction() as connection:
            return connection.execute("UPDATE calls SET processing_status='PENDING' WHERE processing_status='RUNNING'").rowcount

    def pending_keys(self) -> list[str]:
        rows = self._connection.execute("SELECT logical_key FROM calls WHERE processing_status='PENDING' ORDER BY first_sequence").fetchall()
        return [row["logical_key"] for row in rows]

    def call_status(self, logical_key: str) -> str | None:
        row = self._connection.execute("SELECT processing_status FROM calls WHERE logical_key=?", (logical_key,)).fetchone()
        return row["processing_status"] if row else None

    def stored_text(self) -> str:
        """Testing-only inspection surface for asserting redaction at rest."""
        rows = self._connection.execute("SELECT sanitized_call_json FROM calls UNION ALL SELECT sanitized_event_json FROM normalized_events").fetchall()
        return "\n".join(row[0] for row in rows)

    def dashboard_overview(self, policy_categories: dict[str, str]) -> dict[str, Any]:
        calls = self._connection.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        status_counts = {row["verdict_status"]: row["count"] for row in self._connection.execute("SELECT verdict_status, COUNT(*) AS count FROM audit_results GROUP BY verdict_status")}
        violations: dict[str, int] = {}
        recent: list[dict[str, Any]] = []
        rows = self._connection.execute(
            """SELECT calls.call_id, calls.agent_version, calls.call_date, calls.first_sequence, audit_results.verdict_status, audit_results.verdict_json
               FROM calls LEFT JOIN audit_results ON calls.logical_key=audit_results.logical_key
               ORDER BY calls.first_sequence DESC LIMIT 10"""
        ).fetchall()
        for row in rows:
            verdict = json.loads(row["verdict_json"]) if row["verdict_json"] else None
            if verdict:
                for finding in verdict["results"]:
                    if finding["status"] == "VIOLATION":
                        category = policy_categories.get(finding["policy_id"], "uncategorized")
                        violations[category] = violations.get(category, 0) + 1
            recent.append({
                "call_id": row["call_id"], "agent_version": row["agent_version"], "call_date": row["call_date"],
                "source_sequence": row["first_sequence"], "status": row["verdict_status"],
            })
        return {"total_calls": calls, "status_counts": status_counts, "violation_distribution": violations, "recent_activity": recent}

    def list_results(self, *, page: int, page_size: int, status: str | None = None, policy_id: str | None = None, agent_version: str | None = None, call_date: str | None = None, call_id: str | None = None) -> dict[str, Any]:
        clauses = ["audit_results.verdict_json IS NOT NULL"]
        parameters: list[Any] = []
        if status:
            clauses.append("audit_results.verdict_status=?")
            parameters.append(status)
        if agent_version:
            clauses.append("calls.agent_version=?")
            parameters.append(agent_version)
        if call_date:
            clauses.append("calls.call_date=?")
            parameters.append(call_date)
        if call_id:
            clauses.append("calls.call_id LIKE ?")
            parameters.append(f"%{call_id}%")
        where = " AND ".join(clauses)
        rows = self._connection.execute(
            f"""SELECT calls.call_id, calls.logical_key, calls.agent_version, calls.call_date, calls.first_sequence,
                       audit_results.verdict_status, audit_results.verdict_json
                FROM calls JOIN audit_results ON calls.logical_key=audit_results.logical_key
                WHERE {where} ORDER BY calls.first_sequence DESC""",
            parameters,
        ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            verdict = json.loads(row["verdict_json"])
            violations = [result for result in verdict["results"] if result["status"] == "VIOLATION"]
            if policy_id and not any(result["policy_id"] == policy_id for result in violations):
                continue
            items.append({
                "call_id": row["call_id"], "logical_key": row["logical_key"], "agent_version": row["agent_version"], "call_date": row["call_date"],
                "source_sequence": row["first_sequence"], "status": row["verdict_status"], "policy_ids": [result["policy_id"] for result in violations],
                "severity": "critical" if any("ACT-" in result["policy_id"] for result in violations) else ("high" if violations else "none"),
            })
        start = (page - 1) * page_size
        return {"total": len(items), "page": page, "page_size": page_size, "items": items[start:start + page_size]}

    def investigation(self, call_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """SELECT calls.logical_key, calls.sanitized_call_json, calls.processing_status, calls.policy_hash,
                       calls.engine_version, audit_results.verdict_json
                FROM calls LEFT JOIN audit_results ON calls.logical_key=audit_results.logical_key WHERE calls.call_id=?""",
            (call_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "logical_key": row["logical_key"], "processing_status": row["processing_status"], "policy_hash": row["policy_hash"],
            "engine_version": row["engine_version"], "call": json.loads(row["sanitized_call_json"]),
            "verdict": json.loads(row["verdict_json"]) if row["verdict_json"] else None,
        }
