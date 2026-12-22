from __future__ import annotations

import random

from subnetbench.analysis import AnalysisSettings, Metric, analyse
from subnetbench.results import ErrorKind, Observation

SETTINGS = AnalysisSettings(alpha=0.05, min_pairs=10, bootstrap_resamples=500, seed=1)


def _obs(
    target: str,
    task: str,
    repeat: int,
    latency: float | None,
    *,
    score: float | None = 1.0,
    available: bool = True,
) -> Observation:
    return Observation(
        target_id=target,
        task_id=task,
        repeat=repeat,
        available=available,
        latency_s=latency if available else None,
        value=None,
        score=score if available else None,
        cost_usd=0.0,
        error_kind=None if available else ErrorKind.TIMEOUT,
        error=None if available else "timed out",
    )


def _series(target: str, base: float, n: int = 30, seed: int = 0) -> list[Observation]:
    rng = random.Random(seed)
    return [_obs(target, f"t{i % 5}", i // 5, base + rng.uniform(0, 0.02)) for i in range(n)]


def test_clear_latency_order_is_ranked() -> None:
    data = {
        "fast": _series("fast", 0.10),
        "mid": _series("mid", 0.30),
        "slow": _series("slow", 0.60),
    }
    _, verdicts = analyse(data, SETTINGS)
    latency = verdicts[Metric.LATENCY]
    assert latency.ranking == ["fast", "mid", "slow"]
    assert len(latency.supported) == 3
    assert all(c.better is not None for c in latency.comparisons)


def test_indistinguishable_targets_are_not_ranked() -> None:
    data = {"a": _series("a", 0.2, seed=1), "b": _series("b", 0.2, seed=2)}
    _, verdicts = analyse(data, SETTINGS)
    latency = verdicts[Metric.LATENCY]
    assert latency.ranking is None
    assert "No ranking" in latency.reason
    assert latency.supported == []


def test_partial_order_refuses_full_ranking_but_keeps_supported_pairs() -> None:
    data = {
        "a": _series("a", 0.10, seed=1),
        "b": _series("b", 0.10, seed=2),
        "c": _series("c", 0.50, seed=3),
    }
    _, verdicts = analyse(data, SETTINGS)
    latency = verdicts[Metric.LATENCY]
    assert latency.ranking is None
    winners = {c.better for c in latency.comparisons if c.better}
    assert winners == {"a", "b"}
    assert len(latency.supported) == 2


def test_too_few_pairs_is_never_ranked() -> None:
    data = {"fast": _series("fast", 0.1, n=6), "slow": _series("slow", 0.9, n=6)}
    _, verdicts = analyse(data, SETTINGS)
    latency = verdicts[Metric.LATENCY]
    assert latency.ranking is None
    assert "need 10" in latency.unresolved[0]
    assert latency.comparisons[0].test is None


def test_pairs_only_use_shared_items() -> None:
    # "b" only has data for the first five items, so only five pairs exist.
    data = {"a": _series("a", 0.1), "b": _series("b", 0.9)[:5]}
    _, verdicts = analyse(data, SETTINGS)
    assert verdicts[Metric.LATENCY].comparisons[0].n_items == 5
    assert verdicts[Metric.LATENCY].ranking is None


def test_availability_uses_mcnemar_and_ranks_clear_gap() -> None:
    up = [_obs("up", f"t{i}", 0, 0.1) for i in range(40)]
    flaky = [_obs("flaky", f"t{i}", 0, 0.1, available=i % 2 == 0) for i in range(40)]
    summaries, verdicts = analyse({"up": up, "flaky": flaky}, SETTINGS)
    verdict = verdicts[Metric.AVAILABILITY]
    assert verdict.ranking == ["up", "flaky"]
    assert verdict.comparisons[0].test is not None
    assert verdict.comparisons[0].test.name == "mcnemar-exact"
    assert summaries["flaky"].availability is not None
    assert summaries["flaky"].availability.estimate == 0.5
    assert summaries["flaky"].errors == {"timeout": 20}
    # Latency is compared only on items where both answered.
    assert verdicts[Metric.LATENCY].comparisons[0].n_items == 20


def test_identical_quality_is_not_ranked() -> None:
    data = {"a": _series("a", 0.1), "b": _series("b", 0.5)}
    _, verdicts = analyse(data, SETTINGS)
    assert verdicts[Metric.QUALITY].ranking is None
    assert verdicts[Metric.LATENCY].ranking == ["a", "b"]


def test_quality_gap_is_ranked() -> None:
    good = [_obs("good", f"t{i}", 0, 0.1, score=1.0) for i in range(30)]
    bad = [_obs("bad", f"t{i}", 0, 0.1, score=0.0 if i < 20 else 1.0) for i in range(30)]
    _, verdicts = analyse({"good": good, "bad": bad}, SETTINGS)
    assert verdicts[Metric.QUALITY].ranking == ["good", "bad"]


def test_single_target_has_no_ranking() -> None:
    _, verdicts = analyse({"only": _series("only", 0.1)}, SETTINGS)
    for verdict in verdicts.values():
        assert verdict.ranking is None


def test_summary_handles_target_that_always_failed() -> None:
    dead = [_obs("dead", f"t{i}", 0, None, available=False) for i in range(12)]
    alive = [_obs("alive", f"t{i}", 0, 0.2) for i in range(12)]
    summaries, verdicts = analyse({"dead": dead, "alive": alive}, SETTINGS)
    assert summaries["dead"].latency_median_s is None
    assert summaries["dead"].quality_mean is None
    assert verdicts[Metric.AVAILABILITY].ranking == ["alive", "dead"]
    # Latency needs two targets with data, so no verdict there.
    assert verdicts[Metric.LATENCY].ranking is None


def test_equal_estimates_explain_why_there_is_no_ranking() -> None:
    data = {"a": _series("a", 0.1), "b": _series("b", 0.1)}
    _, verdicts = analyse(data, SETTINGS)
    assert "same estimate" in verdicts[Metric.AVAILABILITY].reason


def test_tiny_but_significant_latency_gap_is_a_tie() -> None:
    data = {"a": _series("a", 0.100, n=60), "b": _series("b", 0.103, n=60)}
    strict = AnalysisSettings(min_pairs=10, bootstrap_resamples=500, min_latency_effect_s=0.010)
    loose = AnalysisSettings(min_pairs=10, bootstrap_resamples=500, min_latency_effect_s=0.0)
    _, v_strict = analyse(data, strict)
    _, v_loose = analyse(data, loose)
    assert v_loose[Metric.LATENCY].ranking == ["a", "b"]
    assert v_strict[Metric.LATENCY].ranking is None
    assert "smallest effect of interest" in v_strict[Metric.LATENCY].unresolved[0]


def test_skewed_quality_differences_name_no_winner() -> None:
    # a beats b by 0.05 on 19 items and loses by 1.0 on one: the rank test
    # favours a while the mean favours b. No winner may be printed.
    a = [_obs("a", f"t{i}", 0, 0.1, score=1.0 if i < 19 else 0.0) for i in range(20)]
    b = [_obs("b", f"t{i}", 0, 0.1, score=0.95 if i < 19 else 1.0) for i in range(20)]
    _, verdicts = analyse({"a": a, "b": b}, SETTINGS)
    quality = verdicts[Metric.QUALITY]
    assert quality.ranking is None
    assert quality.supported == []
    assert quality.comparisons[0].status == "inconsistent"


def test_skewed_latency_differences_name_no_winner() -> None:
    # a is 20 ms faster on 21 items and 500 ms slower on 19.
    a = [_obs("a", f"t{i}", 0, 0.08 if i < 21 else 0.6) for i in range(40)]
    b = [_obs("b", f"t{i}", 0, 0.10) for i in range(40)]
    _, verdicts = analyse({"a": a, "b": b}, SETTINGS)
    latency = verdicts[Metric.LATENCY]
    assert latency.ranking is None
    assert latency.supported == []


def test_large_availability_gap_does_not_overflow() -> None:
    up = [_obs("up", f"t{i}", 0, 0.1) for i in range(1100)]
    down = [_obs("down", f"t{i}", 0, None, available=False) for i in range(1100)]
    _, verdicts = analyse({"up": up, "down": down}, SETTINGS)
    assert verdicts[Metric.AVAILABILITY].ranking == ["up", "down"]


def test_statements_use_configured_confidence() -> None:
    settings = AnalysisSettings(confidence=0.5, bootstrap_resamples=500, min_pairs=10)
    data = {"a": _series("a", 0.1), "b": _series("b", 0.4)}
    _, verdicts = analyse(data, settings)
    assert "50% CI" in verdicts[Metric.LATENCY].supported[0]


def test_gap_exactly_at_threshold_counts() -> None:
    data = {
        "a": [_obs("a", f"t{i}", 0, 0.1) for i in range(20)],
        "b": [_obs("b", f"t{i}", 0, 0.11) for i in range(20)],
    }
    _, verdicts = analyse(data, SETTINGS)
    assert verdicts[Metric.LATENCY].ranking == ["a", "b"]


def test_equal_medians_are_ordered_by_paired_evidence() -> None:
    # Both medians are 1.0 s, but on the 20 shared items a is always faster;
    # b's extra unpaired items pull its median down to a tie.
    a = [_obs("a", f"t{i}", 0, 1.0) for i in range(20)]
    b = (
        [_obs("b", f"t{i}", 0, 1.1) for i in range(20)]
        + [_obs("b", f"u{i}", 0, 0.5) for i in range(19)]
        + [_obs("b", f"v{i}", 0, 1.0) for i in range(2)]
    )
    summaries, verdicts = analyse({"b": b, "a": a}, SETTINGS)
    assert summaries["a"].latency_median_s is not None
    assert summaries["b"].latency_median_s is not None
    assert summaries["a"].latency_median_s.estimate == summaries["b"].latency_median_s.estimate
    assert verdicts[Metric.LATENCY].ranking == ["a", "b"]


def test_duplicate_items_are_rejected() -> None:
    import pytest

    dup = [_obs("a", "t0", 0, 0.1), _obs("a", "t0", 0, 0.2)]
    with pytest.raises(ValueError, match="duplicate"):
        analyse({"a": dup}, SETTINGS)
