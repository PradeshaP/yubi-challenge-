"""Offline command line entry point for the mandatory VoiceGuard path."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from .benchmark import run_benchmark, write_benchmark
from .generator import generate_envelopes
from .ledger import SQLiteLedger
from .metrics import calculate_policy_metrics, metrics_as_json
from .models import InputValidationError, canonical_json
from .pipeline import AuditPipeline
from .policy import PolicyLintError, load_policy_bundle
from .security import load_hmac_key


def _audit(arguments: argparse.Namespace) -> int:
    bundle = load_policy_bundle(arguments.policies)
    output_lines: list[str] = []
    records: list[dict] = []
    predictions: list[dict] = []
    processed_count = 0
    ledger = SQLiteLedger(arguments.ledger, load_hmac_key())
    try:
        pipeline = AuditPipeline(bundle, ledger, fixture_mode=True)
        with Path(arguments.input).open("r", encoding="utf-8") as source:
            for line_number, line in enumerate(source, start=1):
                if not line.strip():
                    continue
                processed_count += 1
                try:
                    raw = json.loads(line)
                except json.JSONDecodeError as error:
                    output_lines.append(canonical_json({
                        "delivery_id": f"line-{line_number}",
                        "source_sequence": line_number,
                        "status": "INCONCLUSIVE",
                        "input_errors": [{"code": "INVALID_JSON", "message": str(error)}],
                    }))
                    continue
                if not isinstance(raw, dict):
                    output_lines.append(canonical_json({
                        "delivery_id": f"line-{line_number}",
                        "source_sequence": line_number,
                        "status": "INCONCLUSIVE",
                        "input_errors": [{"code": "INVALID_ENVELOPE", "message": "each JSONL line must be an object"}],
                    }))
                    continue
                records.append(raw)
                try:
                    processed = pipeline.process(raw)
                    if processed.verdict:
                        prediction = dict(processed.verdict)
                        prediction["delivery_id"] = processed.delivery_id
                        prediction["source_sequence"] = processed.source_sequence
                        predictions.append(prediction)
                    if processed.emitted and processed.verdict:
                        output_lines.append(canonical_json(predictions[-1]))
                    elif processed.disposition.value == "CONFLICTING_PAYLOAD":
                        output_lines.append(canonical_json({"delivery_id": processed.delivery_id, "source_sequence": processed.source_sequence, "status": "INCONCLUSIVE", "reason_code": "CONFLICTING_PAYLOAD"}))
                except (KeyError, InputValidationError, ValueError) as error:
                    output_lines.append(canonical_json({
                        "delivery_id": raw.get("delivery_id", f"line-{line_number}"),
                        "source_sequence": raw.get("source_sequence", line_number),
                        "status": "INCONCLUSIVE",
                        "input_errors": getattr(error, "errors", [{"code": "INVALID_INPUT", "message": str(error)}]),
                    }))
    finally:
        ledger.close()
    output_path = Path(arguments.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
    if arguments.metrics:
        metrics_path = Path(arguments.metrics)
        metrics_path.parent.mkdir(parents=True, exist_ok=True)
        metrics_path.write_text(json.dumps(metrics_as_json(calculate_policy_metrics(records, predictions)), sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(f"processed {processed_count} deliveries; emitted {len(output_lines)} new results; wrote {arguments.output}")
    return 0


def _validate_policy(arguments: argparse.Namespace) -> int:
    bundle = load_policy_bundle(arguments.policies)
    print(f"valid policy bundle {bundle.version} ({len(bundle.policies)} invariants, sha256={bundle.bundle_hash})")
    return 0


def _generate(arguments: argparse.Namespace) -> int:
    target = Path(arguments.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as stream:
        for envelope in generate_envelopes(arguments.count, arguments.seed):
            stream.write(canonical_json(envelope) + "\n")
    print(f"generated {arguments.count} synthetic development records at {target}")
    return 0


def _benchmark(arguments: argparse.Namespace) -> int:
    bundle = load_policy_bundle(arguments.policies)
    result = run_benchmark(bundle, arguments.ledger, arguments.count, arguments.seed, arguments.batch_size, not arguments.no_memory)
    write_benchmark(result, arguments.output)
    print(json.dumps(result, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="voiceguard")
    subparsers = parser.add_subparsers(dest="command", required=True)
    audit = subparsers.add_parser("audit", help="audit JSONL delivery envelopes offline")
    audit.add_argument("--input", required=True)
    audit.add_argument("--policies", required=True)
    audit.add_argument("--output", required=True)
    audit.add_argument("--ledger", default="artifacts/voiceguard-ledger.sqlite3")
    audit.add_argument("--metrics")
    audit.set_defaults(func=_audit)
    validate = subparsers.add_parser("validate-policy", help="lint a TOML policy bundle")
    validate.add_argument("--policies", required=True)
    validate.set_defaults(func=_validate_policy)
    generate = subparsers.add_parser("generate-data", help="generate labeled synthetic development JSONL")
    generate.add_argument("--output", required=True)
    generate.add_argument("--count", type=int, default=100)
    generate.add_argument("--seed", type=int, default=20261204)
    generate.set_defaults(func=_generate)
    benchmark = subparsers.add_parser("benchmark", help="benchmark the real engine and SQLite ledger")
    benchmark.add_argument("--policies", required=True)
    benchmark.add_argument("--ledger", required=True)
    benchmark.add_argument("--output", required=True)
    benchmark.add_argument("--count", type=int, default=10_000)
    benchmark.add_argument("--seed", type=int, default=20261204)
    benchmark.add_argument("--batch-size", type=int, default=128)
    benchmark.add_argument("--no-memory", action="store_true", help="disable tracemalloc for a throughput-only run")
    benchmark.set_defaults(func=_benchmark)
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    try:
        return arguments.func(arguments)
    except PolicyLintError as error:
        print("policy lint failed: " + "; ".join(error.errors), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
