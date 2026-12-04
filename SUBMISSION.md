# [Problem 4 — AI Voice Agent Safety & Invariant Verification]

**Candidate Name:** [Full Name]  
**Institution & Roll Identifier:** [College Name | Roll Number]  
**GitHub Repository Link:** [URL]  
**Target Commit Hash:** [Exact 7-to-40 character SHA]

## 1. Problem Definition

VoiceGuard audits autonomous financial-services voice agents against policy violations and safety breaches. It evaluates conversation content, trusted operational events, and contradictions between agent claims and system outcomes.

## 2. Solution Approach with Use Case

Structured calls pass schema validation, immutable TOML policies, deterministic evaluators, and explainable verdict generation. The approach separates spoken claims from trusted system evidence so an agent statement cannot prove that a transaction occurred.

## 3. User Interface Design wherever applicable

Milestone 1 provides a CLI. A read-only dashboard is planned only after the core ledger and invariants are proven.

## 4. System Architecture & Technical Approach

The core has separate conversation, action, and reconciliation planes. Policy rules use event ordering, attribute binding, trust levels, and evidence references. Unsupported policy types fail linting rather than being skipped.

## 5. Invariants, Concurrency & Edge Conditions

The catalogue contains 15 invariants covering authentication, consent, attribute matching, tool scope, duplicate actions, confidentiality, credentials, disclosure, commitments, reconciliation, lockouts, and escalation. Missing system evidence yields INCONCLUSIVE, never PASS. SQLite WAL stores one verdict per logical call; duplicate delivery is idempotent, conflicting same-ID payloads are rejected, and restart recovery requires source replay without persisting raw protected data.

## 6. Empirical Benchmarks & Performance Metrics

A measured 1,000-call synthetic SQLite WAL run on this workstation (Python 3.10, seed 20261204, durable batch 128, tracemalloc enabled) completed in 11.645 seconds: 85.876 calls/sec, 3,128,095-byte peak traced memory, and batch-amortized p50/p95/p99 of 11.065/16.639/16.639 ms. Development and held-out synthetic results are reported separately; no real-world accuracy claim is made.

## 7. Trade-Off Analysis & Scalability Limits

Deterministic local rules favor reproducibility and explainability over broad semantic coverage. SQLite is simple but single-writer; at 10x load, shard by logical call key and implement the existing Ledger interface with PostgreSQL plus per-shard outboxes and order restoration.

## 8. AI Assistance Audit Log

Codex AI assistant used for implementation. Real incidents: (1) the PDF text-extraction command was unavailable, so the four rendered pages were inspected instead. (2) the CLI initially failed when its output parent directory did not exist; the error was observed, diagnosed, and fixed by creating the parent directory. (3) a transaction-claim parser stripped a `TXN-` prefix and returned LOG_GAP instead of detecting a known contradiction; a focused test exposed it and the parser was corrected. (4) an initial linter test fixture repeated TOML global keys, producing a parser failure rather than testing policy linting; the fixture was corrected. No fabricated events are included.
