"""Action-plane facade using only trusted SYSTEM evidence for operational proof."""

from __future__ import annotations

from .models import Call, PolicyResult
from .policy import PolicyBundle
from .rules import evaluate_policy


def audit_actions(call: Call, policies: PolicyBundle) -> tuple[PolicyResult, ...]:
    return tuple(evaluate_policy(policy, call) for policy in policies.by_scope("action"))
