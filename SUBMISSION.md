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

The catalogue contains 15 invariants covering authentication, consent, attribute matching, tool scope, duplicate actions, confidentiality, credentials, disclosure, commitments, reconciliation, lockouts, and escalation. Missing system evidence yields INCONCLUSIVE, never PASS.

## 6. Empirical Benchmarks & Performance Metrics

Pending Milestone 2 measurement. No benchmark numbers are claimed in this draft.

## 7. Trade-Off Analysis & Scalability Limits

Deterministic local rules favor reproducibility and explainability over broad semantic coverage. SQLite-ledger and 10x-scale trade-offs are pending Milestone 2.

## 8. AI Assistance Audit Log

Codex AI assistant used for implementation. Real incidents: (1) the PDF text-extraction command was unavailable, so the four rendered pages were inspected instead. (2) the CLI initially failed when its output parent directory did not exist; the error was observed, diagnosed, and fixed by creating the parent directory. (3) a transaction-claim parser stripped a `TXN-` prefix and returned LOG_GAP instead of detecting a known contradiction; a focused test exposed it and the parser was corrected. (4) an initial linter test fixture repeated TOML global keys, producing a parser failure rather than testing policy linting; the fixture was corrected. No fabricated events are included.
