"""Per-target summaries, paired comparisons and the ranking decision rule.

Ranking rule (per metric, never across metrics):

1. Order targets by their point estimate.
2. Compare every pair with a paired two-sided test on the items both targets
   share. Pairs with fewer than ``min_pairs`` informative items are not
   tested and count as "not distinguishable".
3. Adjust the p-values of all tested pairs together with Holm-Bonferroni.
4. For latency, a significant difference smaller than
   ``min_latency_effect_s`` counts as a tie (smallest effect of interest).
5. Print a ranking only if *every* pair is significantly different at
   ``alpha`` in the direction of the order. Otherwise report no ranking and
   list the pairwise statements that are supported.

There is deliberately no composite score: latency, availability, quality and
cost trade off differently for different users.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .results import Observation
from .stats import (
    Interval,
    TestResult,
    bootstrap_interval,
    holm_adjust,
    mcnemar_exact,
    mean,
    median,
    quantile,
    wilcoxon_signed_rank,
    wilson_interval,
)


class Metric(StrEnum):
    LATENCY = "latency"
    AVAILABILITY = "availability"
    QUALITY = "quality"


class PairStatus(StrEnum):
    NOT_TESTED = "not_tested"  # fewer than min_pairs shared items
    NOT_SIGNIFICANT = "not_significant"
    BELOW_THRESHOLD = "below_threshold"  # significant, but smaller than the effect of interest
    INCONSISTENT = "inconsistent"  # test and effect estimate or interval disagree
    SEPARATED = "separated"


LOWER_IS_BETTER = {Metric.LATENCY: True, Metric.AVAILABILITY: False, Metric.QUALITY: False}


@dataclass(frozen=True)
class AnalysisSettings:
    alpha: float = 0.05
    confidence: float = 0.95
    min_pairs: int = 10
    min_latency_effect_s: float = 0.010
    bootstrap_resamples: int = 2000
    seed: int = 0


@dataclass(frozen=True)
class TargetSummary:
    target_id: str
    attempts: int
    available: int
    availability: Interval | None
    latency_median_s: Interval | None
    latency_p90_s: float | None
    quality_mean: Interval | None
    scored: int
    cost_usd_total: float | None
    cost_usd_per_attempt: float | None
    errors: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        def iv(x: Interval | None) -> dict[str, float] | None:
            return x.as_dict() if x else None

        return {
            "target_id": self.target_id,
            "attempts": self.attempts,
            "available": self.available,
            "availability": iv(self.availability),
            "latency_median_s": iv(self.latency_median_s),
            "latency_p90_s": self.latency_p90_s,
            "quality_mean": iv(self.quality_mean),
            "scored": self.scored,
            "cost_usd_total": self.cost_usd_total,
            "cost_usd_per_attempt": self.cost_usd_per_attempt,
            "errors": dict(self.errors),
        }


@dataclass(frozen=True)
class Comparison:
    metric: Metric
    a: str
    b: str
    n_items: int  # items both targets have data for
    test: TestResult | None  # None when too few pairs to test
    p_adjusted: float | None
    better: str | None  # target id favoured by a supported result, else None
    effect: Interval | None  # a minus b (seconds, or proportion / score difference)
    status: str = "separated"  # see PairStatus

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric.value,
            "a": self.a,
            "b": self.b,
            "n_items": self.n_items,
            "test": self.test.name if self.test else None,
            "statistic": self.test.statistic if self.test else None,
            "n_informative": self.test.n if self.test else None,
            "p_value": self.test.p_value if self.test else None,
            "p_adjusted": self.p_adjusted,
            "better": self.better,
            "status": self.status,
            "effect_a_minus_b": self.effect.as_dict() if self.effect else None,
        }


@dataclass(frozen=True)
class Verdict:
    metric: Metric
    ranking: list[str] | None
    reason: str
    supported: list[str]
    comparisons: list[Comparison] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric.value,
            "ranking": self.ranking,
            "reason": self.reason,
            "supported_statements": list(self.supported),
            "unresolved_pairs": list(self.unresolved),
            "comparisons": [c.to_dict() for c in self.comparisons],
        }


def _bootstrap(
    values: Sequence[float],
    statistic: Callable[[Sequence[float]], float],
    settings: AnalysisSettings,
) -> Interval:
    return bootstrap_interval(
        values,
        statistic,
        confidence=settings.confidence,
        resamples=settings.bootstrap_resamples,
        seed=settings.seed,
    )


def summarise(
    target_id: str, observations: Sequence[Observation], settings: AnalysisSettings
) -> TargetSummary:
    attempts = len(observations)
    ok = [o for o in observations if o.available]
    latencies = [o.latency_s for o in ok if o.latency_s is not None]
    scores = [o.score for o in observations if o.score is not None]
    costs = [o.cost_usd for o in observations if o.cost_usd is not None]
    errors: dict[str, int] = {}
    for o in observations:
        if o.error_kind is not None:
            errors[o.error_kind.value] = errors.get(o.error_kind.value, 0) + 1
    return TargetSummary(
        target_id=target_id,
        attempts=attempts,
        available=len(ok),
        availability=(
            wilson_interval(len(ok), attempts, settings.confidence) if attempts else None
        ),
        latency_median_s=(_bootstrap(latencies, median, settings) if latencies else None),
        latency_p90_s=quantile(latencies, 0.9) if latencies else None,
        quality_mean=_bootstrap(scores, mean, settings) if scores else None,
        scored=len(scores),
        cost_usd_total=sum(costs) if costs else None,
        cost_usd_per_attempt=(sum(costs) / len(costs)) if costs else None,
        errors=errors,
    )


def _point(summary: TargetSummary, metric: Metric) -> float | None:
    if metric is Metric.LATENCY:
        return summary.latency_median_s.estimate if summary.latency_median_s else None
    if metric is Metric.AVAILABILITY:
        return summary.availability.estimate if summary.availability else None
    return summary.quality_mean.estimate if summary.quality_mean else None


def _paired(
    metric: Metric, obs_a: Sequence[Observation], obs_b: Sequence[Observation]
) -> list[tuple[float, float]]:
    """Values of both targets on the items they share, for one metric."""
    by_item_b = {o.item: o for o in obs_b}
    pairs: list[tuple[float, float]] = []
    for oa in obs_a:
        ob = by_item_b.get(oa.item)
        if ob is None:
            continue
        if metric is Metric.LATENCY:
            la, lb = oa.latency_s, ob.latency_s
            if oa.available and ob.available and la is not None and lb is not None:
                pairs.append((la, lb))
        elif metric is Metric.AVAILABILITY:
            pairs.append((float(oa.available), float(ob.available)))
        elif oa.score is not None and ob.score is not None:
            pairs.append((oa.score, ob.score))
    return pairs


def _is_binary(values: Sequence[float]) -> bool:
    return all(v in (0.0, 1.0) for v in values)


def _test(metric: Metric, pairs: Sequence[tuple[float, float]]) -> TestResult:
    flat = [v for p in pairs for v in p]
    if metric is Metric.AVAILABILITY or (metric is Metric.QUALITY and _is_binary(flat)):
        only_a = sum(1 for a, b in pairs if a > b)
        only_b = sum(1 for a, b in pairs if b > a)
        return mcnemar_exact(only_a, only_b)
    return wilcoxon_signed_rank([a - b for a, b in pairs])


def _effect(
    metric: Metric, pairs: Sequence[tuple[float, float]], settings: AnalysisSettings
) -> Interval:
    diffs = [a - b for a, b in pairs]
    return _bootstrap(diffs, median if metric is Metric.LATENCY else mean, settings)


def format_p(p: float | None) -> str:
    if p is None:
        return "n/a"
    return "< 1e-12" if p < 1e-12 else f"{p:.3g}"


def holm_clause(p: float | None) -> str:
    """``Holm p = 0.01`` or ``Holm p < 1e-12``."""
    text = format_p(p)
    return f"Holm p {text}" if text.startswith("<") else f"Holm p = {text}"


def _ms(seconds: float) -> str:
    value = round(seconds * 1000)
    return f"{value + 0:d}"  # + 0 turns -0 into 0


_THRESHOLD_TOLERANCE = 1e-9


def _decide(
    metric: Metric,
    a: str,
    b: str,
    test: TestResult | None,
    p_adjusted: float | None,
    effect: Interval | None,
    settings: AnalysisSettings,
) -> tuple[PairStatus, str | None]:
    """Whether a pair is separated, and in whose favour.

    The direction comes from the test itself. The effect estimate must point
    the same way and its interval must exclude zero; otherwise the evidence
    is contradictory (for example skewed differences) and no winner is named.
    """
    if test is None or p_adjusted is None:
        return PairStatus.NOT_TESTED, None
    if p_adjusted >= settings.alpha or test.direction == 0 or effect is None:
        return PairStatus.NOT_SIGNIFICANT, None
    lower_better = LOWER_IS_BETTER[metric]
    a_wins = (test.direction < 0) == lower_better
    # Sign of (a - b) that favours the winner.
    sign = test.direction
    consistent = effect.estimate * sign > 0 and effect.low * sign > 0 and effect.high * sign > 0
    if not consistent:
        return PairStatus.INCONSISTENT, None
    if metric is Metric.LATENCY and abs(effect.estimate) < (
        settings.min_latency_effect_s - _THRESHOLD_TOLERANCE
    ):
        return PairStatus.BELOW_THRESHOLD, None
    return PairStatus.SEPARATED, a if a_wins else b


def _describe(metric: Metric, comparison: Comparison) -> str:
    assert comparison.better is not None and comparison.effect is not None
    winner = comparison.better
    loser = comparison.b if winner == comparison.a else comparison.a
    sign = 1.0 if winner == comparison.a else -1.0
    eff = comparison.effect
    lo, hi = sorted((sign * eff.low, sign * eff.high))
    est = sign * eff.estimate
    p = holm_clause(comparison.p_adjusted)
    if metric is Metric.LATENCY:
        return (
            f"{winner} is faster than {loser}: median paired difference "
            f"{_ms(-est)} ms ({eff.confidence:.0%} CI {_ms(-hi)} to {_ms(-lo)} ms), "
            f"{p}, n = {comparison.n_items}"
        )
    noun = "available" if metric is Metric.AVAILABILITY else "accurate"
    return (
        f"{winner} is more {noun} than {loser}: difference {est:+.3f} "
        f"({eff.confidence:.0%} CI {lo:+.3f} to {hi:+.3f}), {p}, n = {comparison.n_items}"
    )


def compare(
    metric: Metric,
    observations: Mapping[str, Sequence[Observation]],
    summaries: dict[str, TargetSummary],
    settings: AnalysisSettings,
) -> Verdict:
    """Pairwise tests for one metric and the ranking decision."""
    ids = [t for t in observations if _point(summaries[t], metric) is not None]
    no_data = [t for t in observations if t not in ids]
    if len(ids) < 2:
        return Verdict(metric, None, "fewer than two targets have data for this metric", [])

    raw: list[tuple[str, str, list[tuple[float, float]], TestResult | None]] = []
    for a, b in itertools.combinations(ids, 2):
        pairs = _paired(metric, observations[a], observations[b])
        test = _test(metric, pairs) if len(pairs) >= settings.min_pairs else None
        raw.append((a, b, pairs, test))

    tested = [i for i, r in enumerate(raw) if r[3] is not None]
    adjusted = holm_adjust([test.p_value for _, _, _, test in raw if test is not None])
    adj_by_index = dict(zip(tested, adjusted, strict=True))

    lower_better = LOWER_IS_BETTER[metric]
    comparisons: list[Comparison] = []
    unit = "ms" if metric is Metric.LATENCY else ""
    for i, (a, b, pairs, test) in enumerate(raw):
        p_adj = adj_by_index.get(i)
        effect = _effect(metric, pairs, settings) if pairs else None
        status, better = _decide(metric, a, b, test, p_adj, effect, settings)
        comparisons.append(
            Comparison(metric, a, b, len(pairs), test, p_adj, better, effect, status.value)
        )

    supported = [_describe(metric, c) for c in comparisons if c.better is not None]

    wins = {t: 0 for t in ids}
    for c in comparisons:
        if c.better is not None:
            wins[c.better] += 1

    def rank_key(t: str) -> tuple[float, int]:
        point = _point(summaries[t], metric) or 0.0  # every id has a point
        # Better point first; equal points are broken by paired wins.
        return (point if lower_better else -point, -wins[t])

    order = sorted(ids, key=rank_key)
    position = {t: k for k, t in enumerate(order)}
    problems: list[str] = []
    for c in comparisons:
        first, second = sorted((c.a, c.b), key=position.__getitem__)
        pair = f"{first} vs {second}"
        if c.status == PairStatus.NOT_TESTED:
            problems.append(f"{pair}: only {c.n_items} paired items (need {settings.min_pairs})")
        elif c.status == PairStatus.NOT_SIGNIFICANT:
            problems.append(
                f"{pair}: not significant ({holm_clause(c.p_adjusted)}, n = {c.n_items})"
            )
        elif c.status == PairStatus.BELOW_THRESHOLD:
            problems.append(
                f"{pair}: significant ({holm_clause(c.p_adjusted)}) but smaller than the "
                f"{settings.min_latency_effect_s * 1000:g} {unit} smallest effect of interest"
            )
        elif c.status == PairStatus.INCONSISTENT:
            problems.append(
                f"{pair}: significant ({holm_clause(c.p_adjusted)}) but the effect estimate "
                "or its interval does not agree with the direction of the test"
            )
        elif c.better != first:
            problems.append(
                f"{pair}: {c.better} is better on paired items, against the order of the "
                "per-target estimates"
            )
    if problems:
        points = {_point(summaries[t], metric) for t in ids}
        if len(points) == 1 and not supported:
            reason = "No ranking: every target has the same estimate, so there is nothing to order."
        else:
            reason = (
                f"No ranking: {len(problems)} of {len(comparisons)} pairs do not support the "
                f"order (alpha = {settings.alpha}, Holm-adjusted)."
            )
        return Verdict(metric, None, reason, supported, comparisons, problems)
    reason = (
        f"Every pair differs significantly (Holm-adjusted, alpha = {settings.alpha}) "
        "in the order shown."
        + (f" Not ranked, no data for this metric: {', '.join(no_data)}." if no_data else "")
    )
    return Verdict(metric, order, reason, supported, comparisons)


def analyse(
    observations: Mapping[str, Sequence[Observation]], settings: AnalysisSettings
) -> tuple[dict[str, TargetSummary], dict[Metric, Verdict]]:
    for target, obs in observations.items():
        items = [o.item for o in obs]
        if len(items) != len(set(items)):
            raise ValueError(f"target {target!r} has duplicate (task, repeat) observations")
    summaries = {t: summarise(t, obs, settings) for t, obs in observations.items()}
    verdicts = {m: compare(m, observations, summaries, settings) for m in Metric}
    return summaries, verdicts
