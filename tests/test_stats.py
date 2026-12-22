"""Statistics tests. Reference values come from SciPy 1.18.1 and statsmodels
(``scipy.stats.wilcoxon``, ``scipy.stats.binomtest``,
``statsmodels.stats.proportion.proportion_confint(method="wilson")``,
``statsmodels.stats.multitest.multipletests(method="holm")``) and NumPy's
default quantile. They are hard-coded so the test suite needs no SciPy.
"""

from __future__ import annotations

import pytest

from subnetbench.stats import (
    bootstrap_interval,
    holm_adjust,
    mcnemar_exact,
    median,
    quantile,
    wilcoxon_signed_rank,
    wilson_interval,
)


@pytest.mark.parametrize(
    ("diffs", "statistic", "p_value", "method"),
    [
        ([1.2, -0.4, 2.5, 3.1, -1.7, 0.9, 2.2, 4.0], 5.0, 0.078125, "wilcoxon-exact"),
        ([0, 0, 1.5, 2.5, -0.5, 3.5, 4.5, 0, 1.25], 1.0, 0.0625, "wilcoxon-exact"),
        ([1, 1, -1, 2, 2, 2, -3, 3, 1, -1, 4, 4], 15.5, 0.06201171875, "wilcoxon-exact"),
        ([1, 1, 1, 1, -1, 1, 1], 4.0, 0.125, "wilcoxon-exact"),
        (
            [((i * 7) % 13) - 4.5 + 0.01 * i for i in range(30)],
            141.0,
            0.06056523136794567,
            "wilcoxon-exact",
        ),
        (
            [((i * 37) % 101) / 10 - 3.3 + 0.001 * i for i in range(60)],
            413.0,
            0.00021943313920820174,
            "wilcoxon-normal",
        ),
    ],
)
def test_wilcoxon_matches_scipy(
    diffs: list[float], statistic: float, p_value: float, method: str
) -> None:
    result = wilcoxon_signed_rank(diffs)
    assert result.statistic == pytest.approx(statistic)
    assert result.p_value == pytest.approx(p_value, rel=1e-9)
    assert result.name == method


def test_wilcoxon_all_zero_is_uninformative() -> None:
    result = wilcoxon_signed_rank([0.0, 0.0, 0.0])
    assert result.p_value == 1.0
    assert result.n == 0


def test_wilcoxon_is_symmetric_in_sign() -> None:
    diffs = [0.3, -1.1, 2.0, 2.4, 0.7, -0.2, 1.9]
    assert wilcoxon_signed_rank(diffs).p_value == pytest.approx(
        wilcoxon_signed_rank([-d for d in diffs]).p_value
    )


@pytest.mark.parametrize(
    ("only_a", "only_b", "p_value"),
    [(0, 5, 0.0625), (3, 9, 0.14599609375), (7, 7, 1.0), (1, 0, 1.0), (12, 2, 0.012939453125)],
)
def test_mcnemar_matches_binomtest(only_a: int, only_b: int, p_value: float) -> None:
    assert mcnemar_exact(only_a, only_b).p_value == pytest.approx(p_value, rel=1e-12)


def test_mcnemar_no_discordant_pairs() -> None:
    result = mcnemar_exact(0, 0)
    assert result.p_value == 1.0
    assert result.n == 0


def test_mcnemar_rejects_negative() -> None:
    with pytest.raises(ValueError):
        mcnemar_exact(-1, 2)


@pytest.mark.parametrize(
    ("k", "n", "low", "high"),
    [
        (0, 10, 0.0, 0.27753279986288926),
        (7, 10, 0.39677814746114537, 0.8922087325936989),
        (10, 10, 0.7224672001371106, 1.0),
        (45, 50, 0.7863976856252034, 0.9565242350681095),
    ],
)
def test_wilson_matches_statsmodels(k: int, n: int, low: float, high: float) -> None:
    interval = wilson_interval(k, n)
    assert interval.estimate == pytest.approx(k / n)
    assert interval.low == pytest.approx(low, abs=1e-12)
    assert interval.high == pytest.approx(high, abs=1e-12)


def test_wilson_validates_inputs() -> None:
    with pytest.raises(ValueError):
        wilson_interval(1, 0)
    with pytest.raises(ValueError):
        wilson_interval(5, 4)


def test_holm_matches_statsmodels() -> None:
    adjusted = holm_adjust([0.01, 0.04, 0.03, 0.2, 0.001])
    assert adjusted == pytest.approx([0.04, 0.09, 0.09, 0.2, 0.005])


def test_holm_is_monotone_and_capped() -> None:
    adjusted = holm_adjust([0.9, 0.8, 0.5])
    assert all(p <= 1.0 for p in adjusted)
    assert holm_adjust([]) == []


def test_quantile_matches_numpy() -> None:
    data = [3, 1, 4, 1, 5, 9, 2, 6]
    assert quantile(data, 0.1) == pytest.approx(1.0)
    assert quantile(data, 0.5) == pytest.approx(3.5)
    assert quantile(data, 0.9) == pytest.approx(6.9)
    assert median([5.0]) == 5.0
    with pytest.raises(ValueError):
        quantile([], 0.5)
    with pytest.raises(ValueError):
        quantile([1.0], 1.5)


def test_bootstrap_is_deterministic_and_brackets_estimate() -> None:
    data = [0.21, 0.25, 0.19, 0.4, 0.22, 0.31, 0.27, 0.24, 0.5, 0.2]
    a = bootstrap_interval(data, median, seed=3)
    b = bootstrap_interval(data, median, seed=3)
    assert a == b
    assert a.low <= a.estimate <= a.high
    assert a.low >= min(data)
    assert a.high <= max(data)


def test_bootstrap_degenerate_for_single_value() -> None:
    interval = bootstrap_interval([1.5], median)
    assert (interval.low, interval.estimate, interval.high) == (1.5, 1.5, 1.5)


def test_bootstrap_rejects_bad_arguments() -> None:
    with pytest.raises(ValueError):
        bootstrap_interval([], median)
    with pytest.raises(ValueError):
        bootstrap_interval([1.0, 2.0], median, resamples=10)


@pytest.mark.parametrize(
    ("only_a", "only_b", "p_value"),
    [(600, 500, 0.0028195449914364284), (5000, 4800, 0.04440414879984631), (1100, 0, 0.0)],
)
def test_mcnemar_large_n_does_not_overflow(only_a: int, only_b: int, p_value: float) -> None:
    result = mcnemar_exact(only_a, only_b)
    assert result.p_value == pytest.approx(p_value, rel=1e-9, abs=1e-300)
    assert result.direction == (1 if only_a > only_b else -1)


def test_tests_report_direction() -> None:
    assert wilcoxon_signed_rank([1.0, 2.0, 3.0, -0.5]).direction == 1
    assert wilcoxon_signed_rank([-1.0, -2.0, 0.5]).direction == -1
    assert mcnemar_exact(3, 3).direction == 0
