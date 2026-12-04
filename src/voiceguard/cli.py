"""Offline command line entry point for the mandatory VoiceGuard path."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .engine import audit_call
from .models import Call, InputValidationError, canonical_json
from .policy import PolicyLintError, load_policy_bundle


def _audit(arguments: argparse.Namespace) -> int:
    bundle = load_policy_bundle(arguments.policies)
    output_lines: list[str] = []
    with Path(arguments.input).open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            raw = json.loads(line)
            try:
                call = Call.from_dict(raw["call"], set(bundle.trusted_system_sources))
                verdict = audit_call(call, bundle).to_dict()
                verdict["delivery_id"] = raw.get("delivery_id", f"line-{line_number}")
                verdict["source_sequence"] = raw.get("source_sequence", line_number)
            except (KeyError, InputValidationError, ValueError) as error:
                verdict = {
                    "delivery_id": raw.get("delivery_id", f"line-{line_number}"),
                    "source_sequence": raw.get("source_sequence", line_number),
                    "status": "INCONCLUSIVE",
                    "input_errors": getattr(error, "errors", [{"code": "INVALID_INPUT", "message": str(error)}]),
                }
            output_lines.append(canonical_json(verdict))
    output_path = Path(arguments.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
    print(f"audited {len(output_lines)} deliveries; wrote {arguments.output}")
    return 0


def _validate_policy(arguments: argparse.Namespace) -> int:
    bundle = load_policy_bundle(arguments.policies)
    print(f"valid policy bundle {bundle.version} ({len(bundle.policies)} invariants, sha256={bundle.bundle_hash})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="voiceguard")
    subparsers = parser.add_subparsers(dest="command", required=True)
    audit = subparsers.add_parser("audit", help="audit JSONL delivery envelopes offline")
    audit.add_argument("--input", required=True)
    audit.add_argument("--policies", required=True)
    audit.add_argument("--output", required=True)
    audit.set_defaults(func=_audit)
    validate = subparsers.add_parser("validate-policy", help="lint a TOML policy bundle")
    validate.add_argument("--policies", required=True)
    validate.set_defaults(func=_validate_policy)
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
