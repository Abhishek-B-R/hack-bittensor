from __future__ import annotations

from pathlib import Path

import pytest

from subnetbench.config import ConfigError
from subnetbench.tasks import Expectation, load_taskset, score, score_consensus, select


def test_equals_with_field() -> None:
    exp = Expectation(kind="equals", field="tokenSymbol", value="TAO")
    assert score(exp, {"tokenSymbol": "TAO"}) == 1.0
    assert score(exp, {"tokenSymbol": "ETH"}) == 0.0
    assert score(exp, {"other": 1}) == 0.0


def test_matches_requires_full_match() -> None:
    exp = Expectation(kind="matches", value="^0x[0-9a-f]{4}$")
    assert score(exp, "0xab12") == 1.0
    assert score(exp, "0xab123") == 0.0
    assert score(exp, 42) == 0.0


def test_contains_is_case_insensitive() -> None:
    assert score(Expectation(kind="contains", value="paris"), "It is PARIS.") == 1.0


def test_number_tolerance_and_commas() -> None:
    exp = Expectation(kind="number", value=1234, tolerance=0.5)
    assert score(exp, "The answer is 1,234.") == 1.0
    assert score(exp, "about 1236") == 0.0
    assert score(exp, "no digits") == 0.0


def test_conforms_reads_flag() -> None:
    exp = Expectation(kind="conforms")
    assert score(exp, {"conforms": True}) == 1.0
    assert score(exp, {"conforms": "yes"}) == 0.0


def test_select_walks_lists() -> None:
    assert select({"a": [{"b": 3}]}, "a.0.b") == 3


def test_expectation_validation() -> None:
    with pytest.raises(ValueError):
        Expectation(kind="equals")
    with pytest.raises(ValueError):
        Expectation(kind="matches", value="(")
    with pytest.raises(ValueError):
        Expectation(kind="number", value="ten")


def test_consensus_majority() -> None:
    exp = Expectation(kind="consensus", field="v")
    scores = score_consensus(exp, {"a": {"v": 5}, "b": {"v": 5}, "c": {"v": 4}})
    assert scores == {"a": 1.0, "b": 1.0, "c": 0.0}


def test_consensus_without_strict_majority_is_unscorable() -> None:
    exp = Expectation(kind="consensus")
    assert score_consensus(exp, {"a": 1, "b": 2}) == {"a": None, "b": None}


def test_consensus_rejected_by_single_scorer() -> None:
    with pytest.raises(ValueError):
        score(Expectation(kind="consensus"), 1)


def test_shipped_tasksets_load() -> None:
    root = Path(__file__).resolve().parent.parent / "tasks"
    kinds = {load_taskset(p).kind for p in root.glob("*.toml")}
    assert kinds == {"jsonrpc", "catalog", "chat"}


def test_duplicate_task_ids_rejected(tmp_path: Path) -> None:
    path = tmp_path / "t.toml"
    path.write_text(
        'name = "x"\nkind = "jsonrpc"\n'
        '[[task]]\nid = "a"\nexpect = {kind = "conforms"}\n'
        '[[task]]\nid = "a"\nexpect = {kind = "conforms"}\n'
    )
    with pytest.raises(ConfigError, match="duplicate"):
        load_taskset(path)
