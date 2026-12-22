from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from subnetbench.metagraph import effective_number, gini, summarise, top_share


def test_gini_reference_values() -> None:
    assert gini([1, 1, 1, 1]) == pytest.approx(0.0)
    assert gini([0, 0, 0, 10]) == pytest.approx(0.75)
    assert gini([1, 2, 3, 4]) == pytest.approx(0.25)
    assert gini([]) is None
    assert gini([0, 0]) is None
    with pytest.raises(ValueError):
        gini([-1, 2])


def test_shares_and_effective_number() -> None:
    assert top_share([5, 3, 2], 1) == pytest.approx(0.5)
    assert top_share([5, 3, 2], 10) == pytest.approx(1.0)
    assert effective_number([1, 1, 1, 1]) == pytest.approx(4.0)
    assert effective_number([1, 0, 0]) == pytest.approx(1.0)
    assert effective_number([0, 0]) is None


@dataclass
class _Balance:
    rao: int


@dataclass
class _Neuron:
    validator_permit: bool
    active: bool
    incentive: float
    dividends: float
    emission: _Balance
    total_stake: _Balance


@dataclass
class _Metagraph:
    netuid: int = 19
    name: str = "raw-name"
    symbol: str = "t"
    block: int = 100
    tempo: int = 360
    max_uids: int = 256
    price: float | None = 0.01
    identity: dict[str, Any] | None = field(
        default_factory=lambda: {"subnet_name": "blockmachine", "subnet_url": "blockmachine.io"}
    )
    raw: dict[str, Any] = field(default_factory=lambda: {"tao_in_emission": 941_513})
    neurons: list[_Neuron] = field(default_factory=list)


def test_summarise_counts_and_spread() -> None:
    neurons = [
        _Neuron(True, True, 0.0, 0.6, _Balance(2_000_000_000), _Balance(900 * 10**9)),
        _Neuron(True, True, 0.0, 0.4, _Balance(1_000_000_000), _Balance(100 * 10**9)),
        _Neuron(False, True, 0.7, 0.0, _Balance(3_000_000_000), _Balance(0)),
        _Neuron(False, True, 0.3, 0.0, _Balance(1_000_000_000), _Balance(0)),
        _Neuron(False, False, 0.0, 0.0, _Balance(0), _Balance(0)),
    ]
    s = summarise(_Metagraph(neurons=neurons))
    assert s.name == "blockmachine"
    assert (s.registered, s.validators, s.miners, s.miners_earning, s.active) == (5, 2, 3, 2, 4)
    assert s.alpha_emitted_last_epoch == pytest.approx(7.0)
    assert s.tao_in_emission_per_block == pytest.approx(0.000941513)
    assert s.incentive_top1_share == pytest.approx(0.7)
    assert s.validator_stake_top1_share == pytest.approx(0.9)
    assert s.incentive_gini == pytest.approx(gini([0.7, 0.3, 0.0]))
    assert s.url == "blockmachine.io"


def test_summarise_subnet_without_identity_or_earners() -> None:
    neurons = [_Neuron(False, False, 0.0, 0.0, _Balance(0), _Balance(0))]
    s = summarise(_Metagraph(identity=None, raw={}, price=None, neurons=neurons))
    assert s.name == "raw-name"
    assert s.incentive_gini is None
    assert s.effective_miners is None
    assert s.price_tao_per_alpha is None
    assert s.tao_in_emission_per_block is None
    assert s.validator_stake_top1_share is None
