from __future__ import annotations

import json

from voiceguard import cli


def test_cli_emits_inconclusive_results_for_malformed_non_object_and_incomplete_jsonl(tmp_path, capsys):
    input_path = tmp_path / "invalid.jsonl"
    output_path = tmp_path / "results.jsonl"
    input_path.write_text(
        '{"delivery_id":\n["not", "an", "envelope"]\n'
        '{"delivery_id":"incomplete","source_sequence":3,"call":{}}\n',
        encoding="utf-8",
    )

    status = cli.main([
        "audit", "--input", str(input_path), "--policies", "policies/invariants.toml",
        "--ledger", str(tmp_path / "ledger.sqlite3"), "--output", str(output_path),
    ])

    assert status == 0
    rows = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines()]
    assert [row["status"] for row in rows] == ["INCONCLUSIVE", "INCONCLUSIVE", "INCONCLUSIVE"]
    assert rows[0]["input_errors"][0]["code"] == "INVALID_JSON"
    assert rows[1]["input_errors"][0]["code"] == "INVALID_ENVELOPE"
    assert rows[2]["input_errors"][0]["code"] == "MISSING_FIELD"
    assert "processed 3 deliveries; emitted 3 new results" in capsys.readouterr().out
