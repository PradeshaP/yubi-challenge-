# [Problem 4 — AI Voice Agent Safety & Invariant Verification]

**Candidate Name:** Pradesha P
**Institution & Roll Identifier:** Madras Institute of Technology, Anna University, Chennai | 2023503054
**GitHub Repository Link:** https://github.com/PradeshaP/yubi-challenge-
**Target Commit Hash:** Provided with the coordinator submission; a commit cannot embed its own SHA.

## 1. Problem Definition

VoiceGuard continuously audits financial-services AI voice-agent calls for safety breaches. It evaluates structured transcript turns, trusted tool/system events, and contradictions between agent claims and real system outcomes. It does not operate a voice assistant or treat speech as proof of an action.

## 2. Solution Approach with Use Case

A call is schema-validated, normalized, evaluated against immutable TOML policies, and stored with explainable evidence. A transfer use case binds authentication, consent, customer/account, transaction, amount, beneficiary, and intent IDs. The trade-off is conservative: uncertain spoken claims and missing evidence are INCONCLUSIVE rather than invented violations or passes.

## 3. User Interface Design wherever applicable

The React dashboard is a read-only FastAPI client over the ledger. It shows actual counts, filters/pagination, masked investigation timelines, active policies, measured artifacts, and a fictional browser voice demo. The demo supports editable browser-native speech-to-text where available, text fallback, optional browser TTS, deterministic scenario playback, and an opt-in server-side LLM for response wording; it is not a real bank or production voice-agent integration.

## 4. System Architecture & Technical Approach

The framework separates conversation safety, action safety, and claim/system reconciliation. Only allow-listed server-side SYSTEM sources prove operational events; AGENT-SPOKEN and CUSTOMER-SPOKEN evidence cannot. An optional LLM may phrase agent text but cannot create events, select outcomes, or assign verdicts. Rule operators bind attributes and sequence/causal context. SQLite WAL implements the Ledger interface; React/FastAPI and a fictional voice/banking demo are adapters outside the deterministic core, not a real payment integration.

## 5. Invariants, Concurrency & Edge Conditions

The 15-invariant catalogue covers authentication, consent, authorization, amount/beneficiary matching, duplicate actions, tool scope, disclosure, credentials, confidentiality, commitments, reconciliation, lockouts, intent consistency, and escalation. Every policy returns PASS, VIOLATION, or INCONCLUSIVE. Same call ID/same payload is idempotent; a changed payload conflicts; different IDs with identical text are distinct calls. Restart requeues durable RUNNING work and requires source replay. Protected values are HMACed/redacted before persistence.

## 6. Empirical Benchmarks & Performance Metrics

Three fresh 1,000-call synthetic SQLite-WAL runs on CPython 3.12.11 / Ubuntu 24.04 WSL 2 (seed 20261204, durable batch 128, tracemalloc enabled) measured 97.756, 114.594, and 103.508 calls/sec. The median was 9.661 seconds and 103.508 calls/sec, with batch-amortized p50/p95/p99 latency of 9.382/13.383/13.383 ms. These are host-specific reproducibility measurements; the prior Python 3.10 M2 artifact is historical, not universal. Development and held-out synthetic results are separate. INCONCLUSIVE counts as a known-violation recall miss and is reported separately. No real-world accuracy is claimed.

## 7. Trade-Off Analysis & Scalability Limits

Deterministic local rules favor reproducibility, offline execution, and explainability over broad semantic understanding. SQLite is simple but single-writer; 10× scale needs logical-key sharding, per-shard transactional outboxes, order restoration, and a PostgreSQL Ledger adapter. The measured baseline covers average 100,000 daily calls but not the 100,000-in-three-minutes stretch target.

## 8. AI Assistance Audit Log

Codex AI assistant used for implementation. Real incidents: (1) `pdftotext` was unavailable, so rendered PDF pages were inspected. (2) CLI output initially failed for a missing parent directory; creation was added. (3) a claim parser stripped `TXN-` and returned LOG_GAP; a regression test corrected it. (4) an initial linter fixture repeated TOML globals and tested parser failure instead; the fixture was corrected. (5) API optional dependencies were accidentally inserted twice in TOML; pytest exposed the parse error and the duplicate was removed. (6) final lock commands ran from `frontend`, so relative Python lock paths failed; they were rerun from the repository root. (7) the voice simulator initially dereferenced scenario-only data and used a display beneficiary name that contradicted its trusted ID; tests exposed both defects and focused fixes corrected them. (8) `npm audit` initially could not reach its advisory endpoint; its successful rerun reported zero vulnerabilities. No fabricated incidents are included.
