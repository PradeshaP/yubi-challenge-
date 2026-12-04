# VoiceGuard Traceability Matrix — Milestone 1

| Requirement | Type | PDF page | M1 evidence |
|---|---|---:|---|
| Problem 4: continuous audit at 100,000 daily calls | Mandatory | 1 | Core two-plane engine and separate future benchmark plan. |
| Required root structure | Mandatory | 2 | `README.md`, `SUBMISSION.md`, `Dockerfile`, `src/`, `tests/`. |
| One-command sample execution under three minutes | Mandatory | 2 | Docker command in README; pending local Docker verification because Docker is unavailable on this host. |
| Strict dependency pinning | Mandatory | 2 | Dependency-free runtime; exact, hash-locked test dependencies. |
| Empirical invariant proof | Mandatory | 2 | 34 pytest tests for contracts, policy linting, safety rules, reconciliation, fail-closed behavior, ledger recovery, redaction, and metamorphic/deterministic properties. |
| Dynamic/adversarial generalization | Mandatory | 2 | TOML policy catalogue, no call-ID lookup logic, input/schema and hostile-text tests. |
| Freeze submitted SHA after deadline | Mandatory | 2 | Final milestone checklist pending; no remote push will occur automatically. |
| Eight-section report and 800-word cap | Mandatory | 3 | Draft `SUBMISSION.md` and deterministic word counter. |
| Correctness/invariants 35%; rigor 25%; performance 20%; defense 20% | Mandatory | 4 | M1 prioritizes correctness and maintainability; M2/M3 add measurement, ledger, API/UI, and defense guide. |

## Engineering mandates through M2

- Financial-services customer-support domain with structured transcripts and trusted tool/system events.
- System evidence is trusted only when its source is listed in the immutable policy bundle.
- Spoken customer or agent content is never proof that a system action occurred.
- A newly authored policy using a supported rule type runs without code changes; an unknown rule type fails linting instead of being skipped.
- PDF sample execution and the additional 100,000-call-in-three-minutes benchmark are distinct requirements.
- SQLite WAL is the required execution ledger. Its recovery model requires at-least-once source replay because raw protected input is not persisted.
- Development and held-out data sets are synthetic and reported separately; no metric is presented as real-world accuracy.

## Recorded ambiguities

- The PDF supplies no transcript/event schema, policy list, data set, latency target, or calendar date for its Sunday deadline. VoiceGuard's schemas and policies are engineering choices, not claimed Yubi formats.
- “Continuously audit” can mean batch or online processing. M1 provides an offline JSONL path; M2 adds the durable ledger and recovery behavior needed for continuous ingestion.
- The PDF's illustrative “zero double-fills for Problem 4” and references to Problems 7 and 10 do not match its five listed challenges. VoiceGuard therefore proves problem-relevant invariants such as idempotent verdict persistence rather than adopting that example literally.
- The PDF's repository diagram ambiguously describes Dockerfile versus pinned lockfile. M1 includes both the Dockerfile and a hash-locked test dependency file; the runtime itself has no third-party dependency.

