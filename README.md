# VoiceGuard

VoiceGuard is an explainable, deterministic safety auditor for autonomous AI voice agents in financial-services customer support. It audits what an agent says, what trusted systems report it did, and contradictions between the two. It is **not** a chatbot or a banking-action service.

## What it verifies

- Conversation safety: mandatory recording disclosure, credential/card leakage, cross-customer confidential disclosure, and prohibited commitments.
- Action safety: authentication, consent, authorization, amount/beneficiary binding, duplicate side effects, tool scope, lockout handling, intent alignment, and escalation.
- Reconciliation: a claimed transfer success must agree with the trusted system result.

The active TOML catalogue has 15 machine-readable invariants. A policy using a supported rule type is loaded as data; an unknown rule type fails policy linting rather than being skipped.

## Mandatory offline audit command

This is the PDF-required, dependency-free audit path. It builds and runs checked-in synthetic sample data without runtime network/API access:

```sh
docker build -t voiceguard:latest . && docker run --rm --network none voiceguard:latest
```

Docker was not available on the development host, so clean Docker timing and offline-container execution remain unverified. The image uses an exact Python release tag; replace it with a verified image digest before final submission. The core uses only Python's standard library at runtime.

## Local core workflow

Target runtime: Python 3.12. Development verification ran on Python 3.10.10 because that is the available host interpreter.

```sh
python -m pip install --require-hashes -r requirements-dev.lock
python -m pytest
PYTHONPATH=src python -m voiceguard.cli validate-policy --policies policies/invariants.toml
PYTHONPATH=src python -m voiceguard.cli audit --input data/sample.jsonl --policies policies/invariants.toml --ledger artifacts/voiceguard.sqlite3 --output artifacts/sample-results.jsonl
```

For PowerShell, set the module path first:

```powershell
$env:PYTHONPATH = (Resolve-Path src)
```

## Ledger and reliability model

SQLite WAL is the mandatory `Ledger` implementation. Each call uses `tenant_id:call_id` as its logical identity and a canonical payload hash.

| Input condition | Result |
|---|---|
| Same delivery ID and payload | Existing result is reused. |
| New delivery ID, same call ID and payload | Idempotent duplicate; no second result emission. |
| Same call ID, changed payload | Explicit conflict; original is never overwritten. |
| Different call IDs, same transcript | Two independently audited calls. |
| Crash after durable claim | Restart requeues work; source replay safely completes it. |

The ledger stores redacted transcript text and HMACs sensitive structured attributes using `VOICEGUARD_HMAC_KEY`. Set that key outside source control for non-synthetic deployments. Since raw protected values are intentionally not persisted, recovery assumes at-least-once source replay. SQLite is single-writer by design; the documented 10× migration is key-based sharding plus a PostgreSQL `Ledger` adapter and ordered outboxes.

## Data, metrics, and benchmark

All checked-in data is synthetic. `data/FORMAT.md` explains development and held-out JSONL authoring. Generated labels identify deliberate injected mutations; held-out labels are separate synthetic cases and are reported independently.

```sh
PYTHONPATH=src python -m voiceguard.cli generate-data --output data/development/generated.jsonl --count 1000 --seed 20261204
PYTHONPATH=src python -m voiceguard.cli audit --input data/development/synthetic-dev.jsonl --policies policies/invariants.toml --ledger artifacts/dev.sqlite3 --output artifacts/dev-results.jsonl --metrics artifacts/dev-metrics.json
PYTHONPATH=src python -m voiceguard.cli benchmark --policies policies/invariants.toml --ledger artifacts/benchmark.sqlite3 --output artifacts/benchmark.json --count 1000 --seed 20261204
```

Actual M2 baseline: 1,000 calls, seed `20261204`, SQLite WAL, durable batch 128, 11.6447203 seconds, 85.8758282 calls/sec, 3,128,095 peak traced bytes, batch-amortized p50/p95/p99 11.064781/16.638865/16.638865 ms. This covers a 100,000-calls/day average workload, but does **not** meet the 100,000-in-three-minutes engineering stretch target. Synthetic metrics never establish real-world safety accuracy. `INCONCLUSIVE` is tracked separately; for a known synthetic violation it is a recall miss, not a predicted positive.

## Optional API and dashboard

The FastAPI adapter and React dashboard are outside the mandatory core path. Node is used only to build static assets.

```sh
python -m pip install --require-hashes -r requirements-api.lock
cd frontend && npm ci && npm run build && cd ..
PYTHONPATH=src python -m uvicorn voiceguard.api:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. The dashboard reads real ledger rows, supports server-side filters/pagination, provides a masked call investigation, displays the policy catalogue and checked-in measured artifacts, and can run only the checked-in synthetic sample. It does not render transcript HTML or permit policy editing/upload.

The verified React production build took 1.83 seconds and produced 197.28 KB uncompressed JavaScript plus 6.05 KB CSS. `npm ci` reported two dependency advisories (one moderate, one high), but npm’s advisory lookup was unavailable from this host, so details and a safe pinned remediation remain open rather than being changed blindly.

## Repository map

```text
src/voiceguard/       Core, policies, ledger, CLI, metrics, benchmark, API adapter
policies/             Active machine-readable TOML invariant catalogue
data/                 Synthetic sample, development, held-out, and measured artifacts
tests/                Unit, property, integration, recovery, privacy, API, frontend-source tests
frontend/             React/Vite source, npm integrity lock, committed production bundle
docs/                 Traceability, M2 measurement record, and defense preparation
```

## Submission checks

```sh
python scripts/word_count.py SUBMISSION.md
git status --short
git rev-parse HEAD
```

`SUBMISSION.md` must remain at or below 800 words. Fill the candidate/repository/SHA placeholders, confirm the real Sunday deadline date with the coordinator, make the final commit before 5:00 PM IST, submit that exact SHA, and do not push post-cutoff work to the submitted branch.
