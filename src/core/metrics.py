"""Summaries and paired statistics, computed only from stored outcomes."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from itertools import combinations
from math import comb
from typing import Any

import numpy as np

from src.schemas import Case, EvaluatorType, Outcome, Run, Status

MIN_PAIRS = 10
BOOTSTRAP_REPLICATES = 2_000
BOOTSTRAP_SEED = 12_345


@dataclass(frozen=True)
class ModelSummary:
    model_id: str
    requested: int  # planned results, including any never attempted
    attempted: int
    scored: int  # a reply arrived and was scored
    correct: int
    status_counts: dict[str, int]
    covered_accuracy: float | None  # mean of within-case means, scored results only
    all_attempt_success: float | None  # correct / attempted, failures count against the model
    coverage: float  # scored / requested
    json_replies: int
    json_valid: int
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    cost_usd: float | None  # None unless every attempted result has a known cost
    known_cost_usd: float
    unknown_cost_count: int
    category_accuracy: dict[str, float | None]
    category_scored: dict[str, int]
    simulated: bool

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def case_means(outcomes: list[Outcome]) -> dict[str, float]:
    """Trials of one case are averaged first: they are not independent observations."""
    scores: dict[str, list[bool]] = defaultdict(list)
    for o in outcomes:
        if o.passed is not None:
            scores[o.case_id].append(o.passed)
    return {case_id: sum(values) / len(values) for case_id, values in scores.items()}


def _mean(values: list[float]) -> float | None:
    return float(np.mean(values)) if values else None


def summarize(run: Run, cases: list[Case], outcomes: list[Outcome]) -> list[ModelSummary]:
    chosen = set(run.config.case_ids)
    by_id = {c.case_id: c for c in cases if c.case_id in chosen}
    categories = sorted({c.category.value for c in by_id.values()})
    result = []
    for model_id in run.config.model_ids:
        rows = [o for o in outcomes if o.model_id == model_id]
        scored = [o for o in rows if o.passed is not None]
        means = case_means(rows)
        counts = {s.value: sum(o.status == s for o in rows) for s in Status}
        json_rows = [o for o in scored if by_id[o.case_id].evaluator_type == EvaluatorType.JSON]
        latencies = [o.latency_ms for o in rows if o.latency_ms is not None]
        costs = [o.cost_usd for o in rows if o.cost_usd is not None]
        per_category = {k: [v for c, v in means.items() if by_id[c].category.value == k] for k in categories}
        requested = len(chosen) * run.config.trials
        result.append(ModelSummary(
            model_id=model_id, requested=requested, attempted=len(rows), scored=len(scored),
            correct=counts["correct"], status_counts=counts, covered_accuracy=_mean(list(means.values())),
            all_attempt_success=counts["correct"] / len(rows) if rows else None, coverage=len(scored) / requested,
            json_replies=len(json_rows), json_valid=sum(o.schema_valid is True for o in json_rows),
            latency_p50_ms=float(np.percentile(latencies, 50)) if latencies else None,
            latency_p95_ms=float(np.percentile(latencies, 95)) if latencies else None,
            cost_usd=sum(costs) if rows and len(costs) == len(rows) else None, known_cost_usd=sum(costs),
            unknown_cost_count=len(rows) - len(costs), category_accuracy={k: _mean(v) for k, v in per_category.items()},
            category_scored={k: len(v) for k, v in per_category.items()},
            simulated=bool(rows) and all(o.simulated for o in rows),
        ))
    return result


@dataclass(frozen=True)
class PairedComparison:
    model_a: str
    model_b: str
    pairs: int
    excluded: int  # planned cases without a scored result from both models
    difference: float | None  # accuracy of B minus accuracy of A
    ci_low: float | None
    ci_high: float | None
    only_a_correct: int | None
    only_b_correct: int | None
    mcnemar_p: float | None
    note: str | None
    mcnemar_note: str | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def bootstrap_ci(differences: np.ndarray, replicates: int = BOOTSTRAP_REPLICATES,
                 seed: int = BOOTSTRAP_SEED) -> tuple[float, float]:
    """95% percentile interval, resampling whole cases."""
    if replicates < 1_000:
        raise ValueError("Use at least 1,000 replicates")
    size = len(differences)
    picks = np.random.default_rng(seed).integers(0, size, (replicates, size))
    low, high = np.percentile(differences[picks].mean(axis=1), [2.5, 97.5])
    return float(low), float(high)


def mcnemar_exact(only_a: int, only_b: int) -> float:
    """Two-sided exact test: under no difference, each discordant case is a fair coin flip."""
    n, smaller = only_a + only_b, min(only_a, only_b)
    return min(1.0, 2 * sum(comb(n, k) for k in range(smaller + 1)) / 2**n)


def compare(run: Run, outcomes: list[Outcome], model_a: str, model_b: str) -> PairedComparison:
    a = case_means([o for o in outcomes if o.model_id == model_a])
    b = case_means([o for o in outcomes if o.model_id == model_b])
    shared = sorted(a.keys() & b.keys())
    excluded = len(run.config.case_ids) - len(shared)
    if len(shared) < MIN_PAIRS:
        note = f"Not available: {len(shared)} shared scored cases, at least {MIN_PAIRS} needed"
        return PairedComparison(model_a, model_b, len(shared), excluded, None, None, None, None, None, None, note, None)
    differences = np.array([b[c] - a[c] for c in shared])
    low, high = bootstrap_ci(differences)
    if run.config.trials != 1:
        only_a = only_b = p_value = None
        mcnemar_note = "Not applicable: McNemar's test needs exactly one result per case"
    else:
        only_a, only_b = int((differences < 0).sum()), int((differences > 0).sum())
        p_value = mcnemar_exact(only_a, only_b)
        mcnemar_note = None
    return PairedComparison(model_a, model_b, len(shared), excluded, float(differences.mean()), low, high,
                            only_a, only_b, p_value, None, mcnemar_note)


def all_comparisons(run: Run, outcomes: list[Outcome]) -> list[PairedComparison]:
    return [compare(run, outcomes, a, b) for a, b in combinations(run.config.model_ids, 2)]


def headline(run: Run, outcomes: list[Outcome]) -> str:
    """One plain sentence for a two-model run, generated from the stored results."""
    if len(run.config.model_ids) != 2:
        return "Only one model was run, so there is nothing to compare." if len(run.config.model_ids) == 1 else (
            "Several models were compared; treat each pairwise difference as exploratory.")
    result = compare(run, outcomes, *run.config.model_ids)
    if result.difference is None:
        return f"No accuracy comparison yet. {result.note}."
    better, worse = (result.model_b, result.model_a) if result.difference >= 0 else (result.model_a, result.model_b)
    gap = abs(result.difference) * 100
    low, high = sorted((abs(result.ci_low) * 100, abs(result.ci_high) * 100))
    if result.ci_low <= 0 <= result.ci_high:
        return (f"No clear accuracy difference: {result.model_b} minus {result.model_a} was {result.difference * 100:+.1f} "
                f"points (95% interval {result.ci_low * 100:+.1f} to {result.ci_high * 100:+.1f}) "
                f"on {result.pairs} shared cases.")
    text = (f"{better} was {gap:.1f} percentage points more accurate than {worse} on {result.pairs} shared cases "
            f"(95% interval {low:.1f} to {high:.1f}).")
    if result.mcnemar_p is not None and result.mcnemar_p >= 0.05:
        text += f" The evidence is borderline: an exact test gives p = {result.mcnemar_p:.2g}."
    return text
