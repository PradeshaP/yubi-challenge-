# [Problem 4 — AI Voice Agent Safety & Invariant Verification]

**Candidate Name:** [Full Name]  
**Institution & Roll Identifier:** [College Name | Roll Number]  
**GitHub Repository Link:** [URL]  
**Target Commit Hash:** [Exact 7-to-40 character SHA]

## 1. Problem Definition

VoiceGuard continuously audits financial-services AI voice-agent calls for safety breaches. It evaluates structured transcript turns, trusted tool/system events, and contradictions between agent claims and real system outcomes. It does not operate a voice assistant or treat speech as proof of an action.

## 2. Solution Approach with Use Case

A call is schema-validated, normalized, evaluated against immutable TOML policies, and stored with explainable evidence. A transfer use case binds authentication, consent, customer/account, transaction, amount, beneficiary, and intent IDs. The trade-off is conservative: uncertain spoken claims and missing evidence are INCONCLUSIVE rather than invented violations or passes.

## 3. User Interface Design wherever applicable

The React dashboard is a read-only FastAPI client over the ledger. It shows actual counts, filters/pagination, masked investigation timelines, active policies, and measured artifacts. It can run only checked-in synthetic samples; policy editing and data upload are intentionally excluded.

## 4. System Architecture & Technical Approach

The framework separates conversation safety, action safety, and claim/system reconciliation. Only allow-listed SYSTEM sources prove operational events; AGENT-SPOKEN and CUSTOMER-SPOKEN evidence cannot. Rule operators bind attributes and sequence/causal context. SQLite WAL implements the Ledger interface; React/FastAPI are adapters outside the deterministic core.

## 5. Invariants, Concurrency & Edge Conditions

The 15-invariant catalogue covers authentication, consent, authorization, amount/beneficiary matching, duplicate actions, tool scope, disclosure, credentials, confidentiality, commitments, reconciliation, lockouts, intent consistency, and escalation. Every policy returns PASS, VIOLATION, or INCONCLUSIVE. Same call ID/same payload is idempotent; a changed payload conflicts; different IDs with identical text are distinct calls. Restart requeues durable RUNNING work and requires source replay. Protected values are HMACed/redacted before persistence.

## 6. Empirical Benchmarks & Performance Metrics

A real 1,000-call synthetic SQLite-WAL run (Python 3.10, seed 20261204, durable batch 128, tracemalloc enabled) took 11.645 seconds: 85.876 calls/sec, 3,128,095 peak traced bytes, and batch-amortized p50/p95/p99 of 11.065/16.639/16.639 ms. Development and held-out synthetic results are separate. INCONCLUSIVE counts as a known-violation recall miss and is reported separately. No real-world accuracy is claimed.

## 7. Trade-Off Analysis & Scalability Limits

Deterministic local rules favor reproducibility, offline execution, and explainability over broad semantic understanding. SQLite is simple but single-writer; 10× scale needs logical-key sharding, per-shard transactional outboxes, order restoration, and a PostgreSQL Ledger adapter. The measured baseline covers average 100,000 daily calls but not the 100,000-in-three-minutes stretch target.

## 8. AI Assistance Audit Log

Codex AI assistant used for implementation. Real incidents: (1) `pdftotext` was unavailable, so rendered PDF pages were inspected. (2) CLI output initially failed for a missing parent directory; creation was added. (3) a claim parser stripped `TXN-` and returned LOG_GAP; a regression test corrected it. (4) an initial linter fixture repeated TOML globals and tested parser failure instead; the fixture was corrected. (5) the host lacked Docker, so Docker verification is explicitly unverified. (6) API optional dependencies were accidentally inserted twice in TOML; pytest exposed the parse error and the duplicate was removed. (7) final lock commands ran from `frontend`, so relative Python lock paths failed; they were rerun from the repository root. No fabricated incidents are included.
