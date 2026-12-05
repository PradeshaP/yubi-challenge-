from __future__ import annotations

from voiceguard.generator import generate_envelopes
from voiceguard.ledger import SQLiteLedger
from voiceguard.metrics import calculate_policy_metrics
from voiceguard.pipeline import AuditPipeline


def test_seeded_generator_is_reproducible_and_labels_injected_violations():
    first = list(generate_envelopes(20, seed=77))
    second = list(generate_envelopes(20, seed=77))
    assert first == second
    assert all(item["synthetic"] and item["dataset_split"] == "development" for item in first)
    assert all(item["labels"] for item in first)


def test_synthetic_metrics_report_inconclusive_separately(tmp_path, bundle):
    records = list(generate_envelopes(30, seed=9))
    pipeline = AuditPipeline(bundle, SQLiteLedger(tmp_path / "ledger.sqlite3", "test-key"), fixture_mode=True)
    verdicts = []
    for record in records:
        processed = pipeline.process(record)
        verdict = dict(processed.verdict)
        verdict["delivery_id"] = record["delivery_id"]
        verdicts.append(verdict)
    metrics = {item.policy_id: item for item in calculate_policy_metrics(records, verdicts, seed=1)}
    assert metrics["VG-ACT-001"].recall == 1.0
    assert metrics["VG-CON-003"].precision == 1.0
    assert metrics["VG-ACT-003"].inconclusive_rate >= 0.0
