# VoiceGuard Defense Guide

## One-minute explanation

VoiceGuard audits an existing AI voice agent; it is not a voice assistant. It reads structured transcript turns and trusted bank-system events, checks a machine-readable policy catalogue, and produces explainable `PASS`, `VIOLATION`, or `INCONCLUSIVE` results. Only configured `SYSTEM` sources prove a transfer, authentication, consent, or escalation.

## Request-to-verdict walkthrough

1. `models.py` validates the call schema, IDs, ordering, source, and trust level.
2. `policy.py` loads/lints TOML. Unsupported types, duplicate IDs, and simple policy contradictions fail early.
3. `conversation.py`, `actions.py`, and `reconciliation.py` separate evidence planes.
4. `rules.py` binds customer/account/transaction/intent attributes and creates evidence references.
5. `engine.py` aggregates policy results. An unexpected exception becomes `INCONCLUSIVE/ENGINE_ERROR`, never PASS.
6. `ledger.py` redacts/HMACs protected values and commits audit outcomes in SQLite WAL.
7. `pipeline.py` applies idempotency, conflicts, recovery, and bounded result ordering.
8. `api.py` and the React dashboard are adapters; neither changes core audit logic.

## Decisions you should defend

| Decision | Rationale |
|---|---|
| TOML policies | A new supported-policy instance is data, not code. A new semantic operator honestly requires code and tests. |
| SYSTEM trust boundary | Customer/agent language can be wrong or malicious. Tool-gateway/banking events are the operational proof source. |
| INCONCLUSIVE | Missing evidence is not evidence of safety. PASS would conceal uncertainty. |
| SQLite WAL | Portable, transactional, and simple for the mandatory run. |
| HMAC/redaction | Keeps correlation capability without retaining raw protected values/credentials. |
| Deterministic core | Offline repeatability and invariant proof are stronger than an obligatory LLM judge. |

## Exactly-once and recovery answer

Identity is `tenant_id:call_id`, never transcript text. Same ID/payload is duplicate delivery; same ID/changed payload is a conflict; different IDs with identical content are independent calls. A committed SQLite result is exactly once per logical call. `PENDING → RUNNING → TERMINAL` is durable. Restart requeues `RUNNING`; the source must replay the matching payload because raw protected input is intentionally not stored. A 128-call transaction is all-or-none before acknowledgement.

## Measured performance answer

The real engine plus SQLite WAL processed 1,000 seeded calls in 11.645 seconds (85.876 calls/sec), durable batch 128, with 3.13 MB peak traced memory. That covers a 100,000/day average rate but not the 100,000-in-three-minutes stretch target. Do not claim otherwise. Persistence, not the pure evaluator, is the measured bottleneck.

## Known limitations

- Conversation rules are conservative phrase/pattern checks, not full semantic understanding.
- The claim reconciler handles a narrow structured status-claim pattern; vague speech stays inconclusive.
- Data and labels are synthetic.
- SQLite is one-writer; Docker cannot be verified on this host because its CLI is unavailable.

## Likely questions

**Why no required LLM?** It would make the mandatory offline path non-deterministic and API-dependent. It can become an optional review tier.

**How are events trusted?** The policy bundle allow-lists sources. Input validation rejects a SYSTEM event from an unapproved source. A compromised gateway is an explicit out-of-model limitation.

**How do you handle distributed clocks?** Causal IDs/sequence are primary. Contradictory timing produces `CLOCK_SKEW`/inconclusive instead of a guess.

**How does it generalize?** It has no sample-call lookup table. Generic operators dispatch on rule type and parameters; unknown types fail linting.

## Five modified-constraint scenarios

| Changed constraint | Files to change |
|---|---|
| Sanctions-screening invariant | `policies/invariants.toml`, or also `rules.py`, policy linting, and tests for a new operator. |
| Consent severity wording | `policies/invariants.toml` only for the existing precondition operator. |
| Double daily volume | Measure/tune `pipeline.py` batch size; retain ledger tests. |
| PostgreSQL storage | Add a `Ledger` adapter matching `ledger.py`; engine/rules/API contracts stay intact. |
| Tamil/Hindi semantics | Add independently evaluated local/optional review tier, multilingual held-out cases, and policy documentation. |

## Submission reminders

Fill every header placeholder, confirm the actual Sunday cutoff date, commit before 5:00 PM IST, copy the exact SHA, submit the repository URL, and do not push later commits to the submitted branch.
