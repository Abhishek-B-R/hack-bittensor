"""Small, dependency-free statistics used by the benchmark.

Everything here is deterministic given its inputs (bootstrap takes an explicit
seed). The tests compare each function with SciPy reference values.

Conventions:
* two-sided tests throughout;
* paired tests drop pairs whose difference is exactly zero (Wilcoxon's
  original method, SciPy's ``zero_method="wilcox"``);
* p-values are clipped to ``[0, 1]``.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from statistics import NormalDist

_STD_NORMAL = NormalDist()

# Exact Wilcoxon null distribution is used up to this many non-zero pairs
# (same threshold as SciPy's "auto" method).
_WILCOXON_EXACT_MAX_N = 50


@dataclass(frozen=True)
class Interval:
    """A point estimate with a two-sided confidence interval."""

    estimate: float
    low: float
    high: float
    confidence: float

    def as_dict(self) -> dict[str, float]:
        return {
            "estimate": self.estimate,
            "low": self.low,
            "high": self.high,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class TestResult:
    """Outcome of a two-sided paired test."""

    name: str
    statistic: float
    p_value: float
    n: int  # number of informative pairs (non-zero or discordant)
    #: Which side the data lean to: +1 if A's values tend to be larger than B's
    #: (W+ > W-, or more A-only successes), -1 if smaller, 0 if balanced.
    direction: int = 0


def quantile(values: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile (Hyndman and Fan type 7, NumPy default)."""
    if not values:
        raise ValueError("quantile of an empty sequence")
    if not 0.0 <= q <= 1.0:
        raise ValueError(f"q must be in [0, 1], got {q}")
    xs = sorted(values)
    pos = (len(xs) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(xs[lo])
    frac = pos - lo
    return float(xs[lo] + (xs[hi] - xs[lo]) * frac)


def median(values: Sequence[float]) -> float:
    return quantile(values, 0.5)


def mean(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("mean of an empty sequence")
    return math.fsum(values) / len(values)


def wilson_interval(successes: int, trials: int, confidence: float = 0.95) -> Interval:
    """Wilson score interval for a binomial proportion."""
    if trials <= 0:
        raise ValueError("wilson_interval needs at least one trial")
    if not 0 <= successes <= trials:
        raise ValueError("successes must be between 0 and trials")
    z = _STD_NORMAL.inv_cdf(0.5 + confidence / 2.0)
    p = successes / trials
    denom = 1.0 + z * z / trials
    centre = (p + z * z / (2.0 * trials)) / denom
    half = z * math.sqrt(p * (1.0 - p) / trials + z * z / (4.0 * trials * trials)) / denom
    return Interval(p, max(0.0, centre - half), min(1.0, centre + half), confidence)


def bootstrap_interval(
    values: Sequence[float],
    statistic: Callable[[Sequence[float]], float],
    *,
    confidence: float = 0.95,
    resamples: int = 2000,
    seed: int = 0,
) -> Interval:
    """Percentile bootstrap interval for ``statistic(values)``.

    With fewer than two observations the interval is degenerate (low = high =
    estimate); callers should treat such intervals as uninformative.
    """
    if not values:
        raise ValueError("bootstrap of an empty sequence")
    if resamples < 100:
        raise ValueError("use at least 100 bootstrap resamples")
    point = float(statistic(values))
    n = len(values)
    if n < 2:
        return Interval(point, point, point, confidence)
    rng = random.Random(seed)
    data = list(values)
    stats = sorted(float(statistic(rng.choices(data, k=n))) for _ in range(resamples))
    alpha = 1.0 - confidence
    return Interval(
        point,
        quantile(stats, alpha / 2.0),
        quantile(stats, 1.0 - alpha / 2.0),
        confidence,
    )


def _rank_abs(values: Sequence[float]) -> tuple[list[float], list[int]]:
    """Average ranks of ``abs(values)`` (1-based) and the sizes of tie groups."""
    order = sorted(range(len(values)), key=lambda i: abs(values[i]))
    ranks = [0.0] * len(values)
    ties: list[int] = []
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and abs(values[order[j + 1]]) == abs(values[order[i]]):
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        ties.append(j - i + 1)
        i = j + 1
    return ranks, ties


def _subset_sum_counts(weights: Sequence[int]) -> list[int]:
    """Number of subsets of ``weights`` reaching each total (signs of ranks)."""
    total = sum(weights)
    counts = [0] * (total + 1)
    counts[0] = 1
    for w in weights:
        for s in range(total, w - 1, -1):
            counts[s] += counts[s - w]
    return counts


def wilcoxon_signed_rank(differences: Sequence[float]) -> TestResult:
    """Two-sided Wilcoxon signed-rank test on paired differences.

    Zero differences are dropped. Up to 50 informative pairs the exact
    permutation distribution of the (average) ranks is used, which stays exact
    with tied absolute differences. Beyond that, the normal approximation with
    tie correction and without continuity correction. Both match
    ``scipy.stats.wilcoxon`` defaults.
    """
    nonzero = [float(d) for d in differences if d != 0]
    n = len(nonzero)
    if n == 0:
        return TestResult("wilcoxon", 0.0, 1.0, 0)
    ranks, ties = _rank_abs(nonzero)
    w_plus = math.fsum(r for r, d in zip(ranks, nonzero, strict=True) if d > 0)
    w_minus = n * (n + 1) / 2.0 - w_plus
    statistic = min(w_plus, w_minus)
    direction = (w_plus > w_minus) - (w_plus < w_minus)
    if n <= _WILCOXON_EXACT_MAX_N:
        # Average ranks are multiples of 0.5, so doubling makes them integers.
        doubled = [round(2 * r) for r in ranks]
        counts = _subset_sum_counts(doubled)
        k = round(2 * statistic)
        # Exact integer ratio: no float overflow however large the counts get.
        p = (2 * sum(counts[: k + 1])) / (2**n)
        return TestResult("wilcoxon-exact", statistic, min(1.0, p), n, direction)
    mean_w = n * (n + 1) / 4.0
    var_w = n * (n + 1) * (2 * n + 1) / 24.0 - sum(t**3 - t for t in ties) / 48.0
    if var_w <= 0:
        return TestResult("wilcoxon-normal", statistic, 1.0, n, direction)
    z = (statistic - mean_w) / math.sqrt(var_w)
    p = 2.0 * _STD_NORMAL.cdf(-abs(z))
    return TestResult("wilcoxon-normal", statistic, min(1.0, p), n, direction)


def _binom_tail_count(k: int, n: int) -> int:
    """Sum of C(n, i) for i = 0..k, as an exact integer."""
    total = 0
    term = 1  # C(n, 0)
    for i in range(k + 1):
        if i:
            term = term * (n - i + 1) // i
        total += term
    return total


def mcnemar_exact(only_a: int, only_b: int) -> TestResult:
    """Exact McNemar test (two-sided binomial on discordant pairs).

    ``only_a`` counts pairs where A succeeded and B failed; ``only_b`` the
    reverse. Concordant pairs carry no information and are not passed in.
    """
    if only_a < 0 or only_b < 0:
        raise ValueError("discordant counts must be non-negative")
    n = only_a + only_b
    if n == 0:
        return TestResult("mcnemar-exact", 0.0, 1.0, 0)
    k = min(only_a, only_b)
    # Python divides big integers exactly into a correctly rounded float, so
    # this neither overflows nor loses precision for any n.
    p = (2 * _binom_tail_count(k, n)) / (2**n)
    direction = (only_a > only_b) - (only_a < only_b)
    return TestResult("mcnemar-exact", float(k), min(1.0, p), n, direction)


def holm_adjust(p_values: Sequence[float]) -> list[float]:
    """Holm-Bonferroni step-down adjusted p-values, in the input order."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        value = min(1.0, (m - rank) * p_values[idx])
        running = max(running, value)
        adjusted[idx] = running
    return adjusted
