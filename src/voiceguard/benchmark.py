"""Reproducible, measured benchmark harness; timing stays outside audit logic."""

from __future__ import annotations

import gc
import json
from pathlib import Path
import statistics
import time
import tracemalloc
from typing import Any

from .generator import generate_envelopes
from .ledger import SQLiteLedger
from .pipeline import AuditPipeline
from .policy import PolicyBundle


def _percentile(values: list[int], percentile: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower, upper = int(position), min(int(position) + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def run_benchmark(bundle: PolicyBundle, database_path: str | Path, count: int, seed: int, batch_size: int = 128, measure_memory: bool = True) -> dict[str, Any]:
    """Process generated calls through the real ledger and return measured data."""
    gc.collect()
    if measure_memory:
        tracemalloc.start()
    started = time.perf_counter_ns()
    latencies: list[int] = []
    ledger = SQLiteLedger(database_path)
    pipeline = AuditPipeline(bundle, ledger, fixture_mode=True)
    try:
        batch = []
        for envelope in generate_envelopes(count, seed):
            batch.append(envelope)
            if len(batch) == batch_size:
                batch_started = time.perf_counter_ns()
                pipeline.process_batch(batch)
                elapsed = time.perf_counter_ns() - batch_started
                latencies.extend([elapsed // len(batch)] * len(batch))
                batch = []
        if batch:
            batch_started = time.perf_counter_ns()
            pipeline.process_batch(batch)
            elapsed = time.perf_counter_ns() - batch_started
            latencies.extend([elapsed // len(batch)] * len(batch))
    finally:
        ledger.close()
    elapsed_ns = time.perf_counter_ns() - started
    peak_bytes: int | None = None
    if measure_memory:
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    return {
        "dataset_size": count,
        "seed": seed,
        "elapsed_seconds": elapsed_ns / 1_000_000_000,
        "throughput_calls_per_second": count / (elapsed_ns / 1_000_000_000),
        "batch_amortized_latency_ms": {
            "average": statistics.fmean(latencies) / 1_000_000,
            "p50": _percentile(latencies, 0.50) / 1_000_000,
            "p95": _percentile(latencies, 0.95) / 1_000_000,
            "p99": _percentile(latencies, 0.99) / 1_000_000,
        },
        "peak_tracemalloc_bytes": peak_bytes,
        "engine_mode": "single-process SQLite WAL",
        "durable_batch_size": batch_size,
        "memory_measurement_enabled": measure_memory,
    }


def write_benchmark(result: dict[str, Any], path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
