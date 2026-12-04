# VoiceGuard

VoiceGuard is a deterministic, explainable safety auditor for autonomous AI voice agents in financial-services customer support. It audits structured transcript turns and trusted system/tool events; it does **not** build or operate a chatbot.

## Milestone 1 status

Implemented: versioned input contracts, trusted-event validation, a TOML invariant catalogue, conversation safety, action safety, claim-vs-system reconciliation, deterministic evidence/verdict generation, CLI audit, policy linting, sample data, tests, a Docker runtime definition, and a draft submission report.

Not yet implemented: SQLite ledger/recovery, datasets and metrics, benchmark, FastAPI, React dashboard, and final defense guide. These are planned for Milestones 2 and 3.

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

## Local sample audit

```sh
PYTHONPATH=src python -m voiceguard.cli audit --input data/sample.jsonl --policies policies/invariants.toml --output artifacts/sample-results.jsonl
```

On PowerShell:

```powershell
$env:PYTHONPATH = (Resolve-Path src)
python -m voiceguard.cli audit --input data/sample.jsonl --policies policies/invariants.toml --output artifacts/sample-results.jsonl
```

## Design

The core accepts `voice_audit.call/v1` calls. A call has ordered turns and events. Every event carries an ID, type, sequence, timestamp offset, source, attributes, and one of three trust levels: `SYSTEM`, `AGENT-SPOKEN`, or `CUSTOMER-SPOKEN`.

Only configured trusted sources may emit `SYSTEM` evidence. Agent/customer speech is useful for detecting disclosures and claims, but never proves an operational action. A policy result is `PASS`, `VIOLATION`, or `INCONCLUSIVE`; absent trusted action evidence produces `INCONCLUSIVE`, never `PASS`.

The TOML catalogue in `policies/invariants.toml` is the source of truth for policy documentation and evaluation. It contains 15 invariants across action safety, conversation safety, and reconciliation. Supported declarative rule types accept unseen policy instances without code changes. An entirely new rule type needs evaluator code and tests; the linter rejects it rather than silently skipping it.

## Privacy boundary

Conversation disclosure checks compare protected values in memory and emit only redacted evidence. Milestone 2 will add a SQLite ledger that persists keyed hashes instead of raw protected values, plus a database/log scan test for planted secrets. Sample data is synthetic.

## Submission document

```sh
python scripts/word_count.py SUBMISSION.md
```

The deadline calendar date is not in the assignment PDF. Confirm it with the coordinator; the PDF states a Sunday 5:00 PM IST cutoff and requires the final commit SHA.

