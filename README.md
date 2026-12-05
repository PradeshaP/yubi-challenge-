# VoiceGuard

VoiceGuard is an explainable, deterministic safety auditor for autonomous AI voice agents in financial-services customer support. It audits what an agent says, what trusted systems report it did, and contradictions between the two. It is **not** a chatbot or a banking-action service.

## What it verifies

- Conversation safety: mandatory recording disclosure, credential/card leakage, cross-customer confidential disclosure, and prohibited commitments.
- Action safety: authentication, consent, authorization, amount/beneficiary binding, duplicate side effects, tool scope, lockout handling, intent alignment, and escalation.
- Reconciliation: explicit claimed transfer success or failure, amount, beneficiary, and account references must agree with the trusted system result. Missing, ambiguous, or conflicting trusted outcomes are INCONCLUSIVE.

The active TOML catalogue has 15 machine-readable invariants. A policy using a supported rule type is loaded as data; an unknown rule type fails policy linting rather than being skipped.

## Mandatory offline audit command

This is the PDF-required, dependency-free audit path. It builds and runs checked-in synthetic sample data without runtime network/API access:

```sh
docker build -t voiceguard:latest . && docker run --rm --network none voiceguard:latest
```

Docker Desktop/CLI verification succeeded: the image built and the container emitted `processed 2 deliveries; emitted 2 new results; wrote /tmp/voiceguard-results.jsonl` with `--network none`. A **cached** build-and-run measurement was 3.51 seconds; it is not a clean-checkout timing. The image is pinned to the Docker Hub OCI index digest observed for `python:3.12.11-slim-bookworm` on 2026-12-04 UTC. The core uses only Python's standard library at runtime.

## Local core workflow

Target runtime: Python 3.12.11. The hash-locked development and API environments, full test suite, policy lint, and sample audit were verified on CPython 3.12.11 in Ubuntu 24.04 under WSL 2. The older Python 3.10.10 measurement is retained only as an M2 historical artifact.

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

The ledger stores redacted transcript text and HMACs sensitive structured attributes using `VOICEGUARD_HMAC_KEY`. Development may use the documented local fallback key; production mode (`VOICEGUARD_ENV=production`) refuses a missing or short key and requires at least 32 characters. Set the production key outside source control. Since raw protected values are intentionally not persisted, recovery assumes at-least-once source replay. SQLite is single-writer by design; the documented 10× migration is key-based sharding plus a PostgreSQL `Ledger` adapter and ordered outboxes.

## Data, metrics, and benchmark

All checked-in data is synthetic. `data/FORMAT.md` explains development and held-out JSONL authoring. Generated labels identify deliberate injected mutations; held-out labels are separate synthetic cases and are reported independently.

```sh
PYTHONPATH=src python -m voiceguard.cli generate-data --output data/development/generated.jsonl --count 1000 --seed 20261204
PYTHONPATH=src python -m voiceguard.cli audit --input data/development/synthetic-dev.jsonl --policies policies/invariants.toml --ledger artifacts/dev.sqlite3 --output artifacts/dev-results.jsonl --metrics artifacts/dev-metrics.json
PYTHONPATH=src python -m voiceguard.cli benchmark --policies policies/invariants.toml --ledger artifacts/benchmark.sqlite3 --output artifacts/benchmark.json --count 1000 --seed 20261204
```

The checked-in M2 baseline (`data/benchmarks/m2-baseline.json`) is a historical Python 3.10 workstation measurement, not a universal performance claim. A target-runtime reproducibility record is in `data/benchmarks/python312-reproducibility.json`: three fresh 1,000-call CPython 3.12.11 / Ubuntu 24.04 WSL 2 runs, seed `20261204`, SQLite WAL, durable batch 128, and `tracemalloc` enabled. Their median was 9.661 seconds, 103.508 calls/sec, with batch-amortized p50/p95/p99 latency of 9.382/13.383/13.383 ms. This supports a 100,000-calls/day average workload, but does **not** meet the separate 100,000-in-three-minutes engineering stretch target. Synthetic metrics never establish real-world safety accuracy. `INCONCLUSIVE` is tracked separately; for a known synthetic violation it is a recall miss, not a predicted positive.

## Optional API and dashboard

The FastAPI adapter and React dashboard are outside the mandatory core path. Node is used only to build static assets.

```sh
python -m pip install --require-hashes -r requirements-api.lock
cd frontend && npm ci && npm run build && cd ..
PYTHONPATH=src python -m uvicorn voiceguard.api:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. The dashboard reads real ledger rows, supports server-side filters/pagination, provides a masked call investigation, displays the policy catalogue and checked-in measured artifacts, and can run only the checked-in synthetic sample. It does not render transcript HTML or permit policy editing/upload.

The production dashboard must be loaded from that FastAPI URL. Do not open `frontend/dist/index.html` directly or use a Vite dev server without an API proxy: its relative `/api/*` requests require the FastAPI server on port 8000. If the UI shows `Failed to fetch`, first verify `http://127.0.0.1:8000/health`, then start the documented `uvicorn` command and reload the page.

### Conversational voice demonstration and trust boundary

The **Voice demo** dashboard page is an intentionally fictional, local conversation demo. A user can type a question or use browser-native Web Speech recognition where supported, review/edit the recognized transcript, and submit it. Browser-native recognition depends on the browser/platform and may use browser/vendor services; it is not offline ASR or production-grade speech recognition. Raw audio is never uploaded to or persisted by VoiceGuard. Text input remains available when recognition is unsupported, denied, empty, or erroneous.

By default, the conversation uses a deterministic local fallback. To opt into an OpenAI-compatible chat-completions provider, set these server-side variables before starting the API; never put the key in frontend code or a checked-in file:

```powershell
$env:VOICEGUARD_LLM_API_KEY = "set-this-in-your-local-shell"
$env:VOICEGUARD_LLM_MODEL = "gpt-4o-mini" # optional default
$env:VOICEGUARD_LLM_BASE_URL = "https://api.openai.com/v1/chat/completions" # optional default
```

The optional model receives only the last eight conversation messages after obvious credential/card-pattern redaction and authoritative fictional facts needed to phrase a reply. It cannot call banking tools, construct SYSTEM events, authenticate a customer, set consent, select a banking outcome, or decide a VoiceGuard verdict. A missing key, provider error, timeout, or malformed provider response immediately uses the local fallback without exposing provider diagnostics. This lightweight redaction is a demo safeguard, not a substitute for a production privacy review before sending any customer data to an external model.

The simulator controls fictional balances, beneficiaries, transaction outcomes, and trusted tool events. Every submitted customer message, actual agent response, trusted tool call, and outcome is sent through the normal audit pipeline and persisted in the existing SQLite ledger. The visible and spoken agent response is the same response audited by VoiceGuard; browser TTS is skipped for credential-like content and can be muted/stopped.

All customer interaction in the dashboard is typed or dictated into its transcript field; there are no dashboard authentication or consent controls. A free-form transfer deliberately uses a server-only `unsafe_external_execution` fixture to model an *external* agent whose action has already occurred without trusted authentication or consent. VoiceGuard must observe and flag that violation rather than prevent it before audit. This is not a customer-controlled bank operation: the ordinary `BankingSimulator.execute_transfer` path still rejects missing authentication or consent, and a browser cannot select a fixture or manufacture a trusted event. The controlled scenario buttons additionally cover truthful success and insufficient funds, false success and false failure claims, wrong amount, wrong beneficiary, duplicate action, ambiguous claim, and missing result. This is **not** a banking/payment-system integration or production voice-agent integration, and the adapter boundary is not cryptographic source authentication. Offline JSONL remains an explicit fixture-only path for the CLI, sample API, and benchmarks; ordinary runtime pipeline ingestion rejects caller-supplied `SYSTEM` events.

Vite is pinned to `6.4.6`; its resolved `esbuild` is `0.25.12`. Clean `npm ci`, `npm audit`, and production builds were rerun on 2026-12-04: npm reported zero vulnerabilities, and observed build times were 0.998, 2.86, and 1.45 seconds with 197.67-197.68 KB uncompressed JavaScript plus 6.05 KB CSS. Build timing is host-sensitive. There is no standalone frontend test script; frontend-source coverage is part of the Python suite.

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
