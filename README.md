# VoiceGuard

VoiceGuard is a deterministic, explainable safety auditor for autonomous AI voice agents in financial-services customer support. It audits structured transcript turns and trusted system/tool events; it does **not** build or operate a chatbot.

## Milestone 2 status

Implemented: versioned input contracts, trusted-event validation, a TOML invariant catalogue, conversation safety, action safety, claim-vs-system reconciliation, deterministic evidence/verdict generation, CLI audit, policy linting, a SQLite WAL ledger, idempotent delivery processing, conflict detection, replay-based crash recovery, bounded reorder buffering, synthetic and held-out datasets, metrics, benchmarks, tests, a Docker runtime definition, and a draft submission report.

Not yet implemented: FastAPI, React dashboard, final submission write-up, defense guide, and final Docker verification. These are planned for Milestone 3.

## Required one-command sample execution

After Docker is available, run this from the repository root:

```sh
docker build -t voiceguard:m1 . && docker run --rm --network none voiceguard:m1
```

The container uses only Python's standard library at runtime and writes its sample report inside the ephemeral container. The command must be measured on the evaluator host; this workstation has no Docker CLI, so it has not been falsely marked verified. The Python base image is pinned to an exact release tag; replace it with a verified digest before final submission.

## Local development and tests

The target runtime is Python 3.12. This host has Python 3.10, used only for M1 test execution through the `tomli` compatibility fallback.

```sh
python -m pip install --require-hashes -r requirements-dev.lock
python -m pytest
```

## Local sample audit and ledger

```sh
PYTHONPATH=src python -m voiceguard.cli audit --input data/sample.jsonl --policies policies/invariants.toml --ledger artifacts/voiceguard.sqlite3 --output artifacts/sample-results.jsonl
```

On PowerShell:

```powershell
$env:PYTHONPATH = (Resolve-Path src)
python -m voiceguard.cli audit --input data/sample.jsonl --policies policies/invariants.toml --ledger artifacts/voiceguard.sqlite3 --output artifacts/sample-results.jsonl
```

## Design

The core accepts `voice_audit.call/v1` calls. A call has ordered turns and events. Every event carries an ID, type, sequence, timestamp offset, source, attributes, and one of three trust levels: `SYSTEM`, `AGENT-SPOKEN`, or `CUSTOMER-SPOKEN`.

Only configured trusted sources may emit `SYSTEM` evidence. Agent/customer speech is useful for detecting disclosures and claims, but never proves an operational action. A policy result is `PASS`, `VIOLATION`, or `INCONCLUSIVE`; absent trusted action evidence produces `INCONCLUSIVE`, never `PASS`.

The TOML catalogue in `policies/invariants.toml` is the source of truth for policy documentation and evaluation. It contains 15 invariants across action safety, conversation safety, and reconciliation. Supported declarative rule types accept unseen policy instances without code changes. An entirely new rule type needs evaluator code and tests; the linter rejects it rather than silently skipping it.

## Ledger, reliability, and privacy boundary

`SQLiteLedger` runs in WAL mode with full synchronous commits. A logical call is keyed by `tenant_id:call_id`; the call's canonical payload hash distinguishes retransmission from a conflicting reuse of the same call ID. A duplicate delivery returns the original verdict without emitting another result. Two calls with different call IDs are always audited separately even if their transcripts are identical.

Calls move from `PENDING` to `RUNNING` to `TERMINAL`. A restart requeues `RUNNING` calls. Because raw protected values are deliberately not stored, recovery depends on the input source replaying the matching delivery; the CLI's JSONL source naturally does this when rerun. The bounded batch transaction commits 128 calls before acknowledgement; a crash before commit replays the batch, while a crash after commit produces idempotent duplicates.

Conversation disclosure checks compare protected values in memory and emit only redacted evidence. The ledger HMACs structured protected identifiers and masks credential-like transcript data before storage. Set `VOICEGUARD_HMAC_KEY` in a non-synthetic deployment; the built-in development key exists only to keep the offline sample command self-contained. Sample data is synthetic.

SQLite's single-writer constraint is intentional for the mandatory path. At 10x load, partition calls by stable logical call key, retain per-partition idempotency keys and ordered outboxes, and migrate the Ledger interface to PostgreSQL or another transactional store.

## Data, metrics, and benchmarks

Generate reproducible development data:

```sh
PYTHONPATH=src python -m voiceguard.cli generate-data --output data/development/generated.jsonl --count 1000 --seed 20261204
```

Audit a labeled data set and produce separate metrics:

```sh
PYTHONPATH=src python -m voiceguard.cli audit --input data/development/synthetic-dev.jsonl --policies policies/invariants.toml --ledger artifacts/dev.sqlite3 --output artifacts/dev-results.jsonl --metrics artifacts/dev-metrics.json
```

Run a real engine-and-ledger benchmark:

```sh
PYTHONPATH=src python -m voiceguard.cli benchmark --policies policies/invariants.toml --ledger artifacts/benchmark.sqlite3 --output artifacts/benchmark.json --count 1000 --seed 20261204
```

The latest measured 1,000-call single-process SQLite WAL run used seed `20261204`, a durable batch size of 128, and Python 3.10 on this workstation: 11.645 seconds, 85.876 calls/sec, 3,128,095 bytes peak traced memory, and batch-amortized p50/p95/p99 latencies of 11.065/16.639/16.639 ms. `tracemalloc` is enabled for that run and affects throughput. This is an actual measured baseline, not a 100,000-call result.

Metrics count an INCONCLUSIVE prediction as a false negative for a known synthetic violation, exclude it from the precision numerator/denominator, and report its rate independently. Development and held-out results are separate. Synthetic results establish only behavior against synthetic labels, never real-world safety accuracy.

## Submission document

```sh
python scripts/word_count.py SUBMISSION.md
```

The deadline calendar date is not in the assignment PDF. Confirm it with the coordinator; the PDF states a Sunday 5:00 PM IST cutoff and requires the final commit SHA.

