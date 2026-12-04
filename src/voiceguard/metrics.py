"""Synthetic-label measurement with explicit INCONCLUSIVE accounting."""

from __future__ import annotations

from dataclasses import dataclass, asdict
import math
import random
from typing import Any, Iterable


@dataclass(frozen=True)
class PolicyMetrics:
    policy_id: str
    true_positive: int
    false_positive: int
    false_negative: int
    true_negative: int
    inconclusive: int
    precision: float | None
    recall: float | None
    f1: float | None
    false_positive_rate: float | None
    inconclusive_rate: float
    f1_confidence_interval: tuple[float, float] | None


def _safe_divide(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _f1(tp: int, fp: int, fn: int) -> float | None:
    precision = _safe_divide(tp, tp + fp)
    recall = _safe_divide(tp, tp + fn)
    if precision is None or recall is None or precision + recall == 0:
        return None
    return 2 * precision * recall / (precision + recall)


def _bootstrap_f1(pairs: list[tuple[bool, bool]], seed: int, samples: int = 200) -> tuple[float, float] | None:
    if not pairs:
        return None
    randomizer = random.Random(seed)
    values: list[float] = []
    for _ in range(samples):
        selected = [pairs[randomizer.randrange(len(pairs))] for _ in pairs]
        tp = sum(expected and actual for expected, actual in selected)
        fp = sum(not expected and actual for expected, actual in selected)
        fn = sum(expected and not actual for expected, actual in selected)
        score = _f1(tp, fp, fn)
        if score is not None:
            values.append(score)
    if not values:
        return None
    values.sort()
    return values[max(0, math.floor(0.025 * (len(values) - 1)))], values[min(len(values) - 1, math.ceil(0.975 * (len(values) - 1)))]


def calculate_policy_metrics(records: Iterable[dict[str, Any]], verdicts: Iterable[dict[str, Any]], seed: int = 17) -> list[PolicyMetrics]:
    """Calculate metrics only for labels explicitly supplied by the data set.

    INCONCLUSIVE predictions are reported separately.  For known violations they
    count as false negatives (they did not catch a safety issue); they are not
    predicted positives and therefore do not enter the precision denominator.
    """
    predicted_by_delivery = {item["delivery_id"]: item for item in verdicts}
    counts: dict[str, dict[str, Any]] = {}
    for record in records:
        prediction = predicted_by_delivery.get(record["delivery_id"])
        result_map = {item["policy_id"]: item["status"] for item in (prediction or {}).get("results", [])}
        for policy_id, expected_status in record.get("labels", {}).items():
            state = counts.setdefault(policy_id, {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "inc": 0, "pairs": []})
            expected_violation = expected_status == "VIOLATION"
            actual_status = result_map.get(policy_id, "INCONCLUSIVE")
            actual_violation = actual_status == "VIOLATION"
            if actual_status == "INCONCLUSIVE":
                state["inc"] += 1
            if expected_violation and actual_violation:
                state["tp"] += 1
            elif expected_violation:
                state["fn"] += 1
            elif actual_violation:
                state["fp"] += 1
            else:
                state["tn"] += 1
            state["pairs"].append((expected_violation, actual_violation))
    output: list[PolicyMetrics] = []
    for policy_id, state in sorted(counts.items()):
        total = state["tp"] + state["fp"] + state["fn"] + state["tn"]
        output.append(PolicyMetrics(
            policy_id=policy_id,
            true_positive=state["tp"], false_positive=state["fp"], false_negative=state["fn"], true_negative=state["tn"], inconclusive=state["inc"],
            precision=_safe_divide(state["tp"], state["tp"] + state["fp"]),
            recall=_safe_divide(state["tp"], state["tp"] + state["fn"]),
            f1=_f1(state["tp"], state["fp"], state["fn"]),
            false_positive_rate=_safe_divide(state["fp"], state["fp"] + state["tn"]),
            inconclusive_rate=(state["inc"] / total) if total else 0.0,
            f1_confidence_interval=_bootstrap_f1(state["pairs"], seed + sum(map(ord, policy_id))),
        ))
    return output


def metrics_as_json(metrics: list[PolicyMetrics]) -> list[dict[str, Any]]:
    return [asdict(metric) for metric in metrics]
