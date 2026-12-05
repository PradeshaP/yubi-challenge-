# Milestone 2 Reliability and Measurement Record

## Durable ledger behavior

`SQLiteLedger` is the mandatory implementation of the `Ledger` interface. It enables WAL mode, full synchronous commits, foreign keys, and explicit transaction boundaries. It stores call metadata, normalized events, policy hash/version, input hash, engine version, processing state, and canonical verdicts.

The ledger never stores raw protected values from structured fields. It HMACs sensitive identifiers with `VOICEGUARD_HMAC_KEY` and redacts protected values, OTPs, card-like numbers, passwords, and CVV-like content in persisted transcript text. The test suite inserts a planted secret and scans persisted ledger text to confirm the secret, raw customer ID, and OTP never appear.

## Exactly-once and recovery semantics

| Condition | Outcome |
|---|---|
| Same delivery ID and same payload | Existing result returned; no new audit-result row. |
| New delivery ID, same logical call ID and identical payload | Existing result returned; no second emitted result. |
| Same call ID, different payload | `CONFLICTING_PAYLOAD`; original call is untouched. |
| Different call IDs, identical content | Two independent audits and result rows. |
| Crash after durable claim, before verdict commit | Restart changes `RUNNING` to `PENDING`; source replay claims and completes the same input. |
| Crash during a bounded durable batch | The transaction commits all or none. The source may replay uncommitted deliveries. |

The system does not claim exactly-once delivery to non-transactional external systems. Tier 2 has no external webhook side effect. It guarantees one committed audit verdict per logical call identity when the source provides at-least-once replay.

## Data and labels

`data/development/synthetic-dev.jsonl` has 110 seeded, generated records. Its labels are derived from injected mutations and are explicitly synthetic. `data/heldout/adversarial.jsonl` has five separately authored synthetic records covering quoted prohibited language, card disclosure, ASR noise, a prompt-injection attempt with no system evidence, and an ambiguous claim. The file format and authoring instructions are in `data/FORMAT.md`.

Development run: all labeled injected targets were detected in this small data set. Its per-policy scores are mostly 1.0 because each case is generated from known injected mechanisms; several policies have no negative examples, so FPR is undefined rather than claimed as zero.

Held-out run: card disclosure and missing disclosure were detected in their one-case slices. The no-system and ambiguous-claim records yielded INCONCLUSIVE as expected. This is a five-record synthetic smoke test, not an accuracy claim.

## Historical M2 benchmark

Command run:

```text
python -m voiceguard.cli benchmark --policies policies/invariants.toml --ledger artifacts/benchmark-1000-batched.sqlite3 --output artifacts/benchmark-1000-batched.json --count 1000 --seed 20261204 --batch-size 128
```

Measured on this workstation using Python 3.10: 1,000 calls in 11.6447203 seconds (85.8758282 calls/sec); peak traced memory 3,128,095 bytes; batch-amortized p50/p95/p99 11.064781/16.638865/16.638865 ms. The measurement includes the real policy engine and SQLite ledger, with `tracemalloc` enabled. It is a historical, environment-specific M2 measurement rather than a universal reproducibility claim. It does not meet the earlier 100,000-calls-in-three-minutes engineering stretch target; it does support a 100,000/day average workload. A 100,000-call full benchmark was not run because the 1,000-call profile predicts it would exceed the three-minute target on this host.

## Target-runtime reproducibility

The final readiness pass reran the same 1,000-call command three times on CPython 3.12.11 / Ubuntu 24.04 under WSL 2 with fresh SQLite-WAL files, seed `20261204`, batch size 128, and `tracemalloc` enabled. Results are preserved in `data/benchmarks/python312-reproducibility.json`. Throughput was 97.756, 114.594, and 103.508 calls/sec; the median was 103.508 calls/sec. Median batch-amortized p50/p95/p99 latency was 9.382/13.383/13.383 ms. These host-specific results still do not meet 100,000 calls in three minutes.

## 10x remediation

SQLite's one-writer design is intentionally simple for the mandatory run. At 10x volume, use key-based shards, per-shard transactional outboxes, a PostgreSQL `Ledger` adapter, and a bounded result-order merge. Policy evaluation is pure and can be parallelized after the durable claim; sequence numbers restore report order.
