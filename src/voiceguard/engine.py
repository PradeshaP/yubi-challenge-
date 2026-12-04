"""Framework-independent orchestration for the two safety planes."""

from __future__ import annotations

from .actions import audit_actions
from .conversation import audit_conversation
from .models import Call, CallVerdict, Evidence, PolicyResult, ReasonCode, VerdictStatus
from .policy import PolicyBundle
from .reconciliation import reconcile_claims


def _fail_closed(policy_id: str) -> PolicyResult:
    return PolicyResult(
        policy_id=policy_id,
        status=VerdictStatus.INCONCLUSIVE,
        reason_codes=(ReasonCode.ENGINE_ERROR,),
        evidence=(Evidence(detail="evaluation error; verdict intentionally not treated as pass"),),
    )


def audit_call(call: Call, policies: PolicyBundle) -> CallVerdict:
    """Produce deterministic per-policy results and one aggregate verdict."""
    results: list[PolicyResult] = []
    for audit_function, scoped in (
        (audit_conversation, policies.by_scope("conversation")),
        (audit_actions, policies.by_scope("action")),
        (reconcile_claims, policies.by_scope("reconciliation")),
    ):
        try:
            results.extend(audit_function(call, policies))
        except Exception:  # A bug in one plane can never yield an implicit PASS.
            results.extend(_fail_closed(policy.policy_id) for policy in scoped)
    ordered = tuple(sorted(results, key=lambda result: result.policy_id))
    if any(result.status is VerdictStatus.VIOLATION for result in ordered):
        status = VerdictStatus.VIOLATION
    elif any(result.status is VerdictStatus.INCONCLUSIVE for result in ordered):
        status = VerdictStatus.INCONCLUSIVE
    else:
        status = VerdictStatus.PASS
    return CallVerdict(call.logical_key, policies.bundle_hash, status, ordered)
