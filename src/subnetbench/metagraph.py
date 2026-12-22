"""On-chain subnet summaries read from the public metagraph.

Reads are free and unsigned (https://bittensor.com/docs/query), so this works
without TAO or a wallet. The bittensor SDK does the SCALE decoding.

"Miners" here are neurons without a validator permit. Incentive spread is
computed over all miners, including those earning nothing, because that is
what a prospective miner competes against.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Protocol

log = logging.getLogger(__name__)

_RAO = 1e9
# The public lite nodes allow about one request per second per IP; a
# metagraph read is several requests, so leave a gap between subnets.
_GAP_BETWEEN_SUBNETS_S = 1.5


class NeuronLike(Protocol):
    validator_permit: bool
    active: bool
    incentive: float
    dividends: float


@dataclass(frozen=True)
class MetagraphSummary:
    netuid: int
    name: str
    symbol: str
    block: int
    tempo: int
    registered: int
    max_uids: int
    validators: int
    miners: int
    miners_earning: int
    active: int
    price_tao_per_alpha: float | None
    tao_in_emission_per_block: float | None
    alpha_emitted_last_epoch: float
    incentive_gini: float | None
    incentive_top1_share: float | None
    incentive_top10_share: float | None
    effective_miners: float | None
    validator_stake_top1_share: float | None
    url: str | None
    description: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def gini(values: Sequence[float]) -> float | None:
    """Gini coefficient of non-negative values (0 = equal, ->1 = concentrated)."""
    if not values:
        return None
    if any(v < 0 for v in values):
        raise ValueError("gini needs non-negative values")
    total = sum(values)
    if total == 0:
        return None
    xs = sorted(values)
    n = len(xs)
    weighted = sum((i + 1) * x for i, x in enumerate(xs))
    return (2.0 * weighted) / (n * total) - (n + 1.0) / n


def top_share(values: Sequence[float], k: int) -> float | None:
    total = sum(values)
    if total <= 0:
        return None
    return sum(sorted(values, reverse=True)[:k]) / total


def effective_number(values: Sequence[float]) -> float | None:
    """Inverse Herfindahl index: how many equal earners the distribution is worth."""
    total = sum(values)
    if total <= 0:
        return None
    return 1.0 / sum((v / total) ** 2 for v in values)


def _rao(balance: Any) -> float:
    """Balance objects expose ``.rao``; plain ints are already rao."""
    raw = getattr(balance, "rao", balance)
    return float(raw) / _RAO


def summarise(mg: Any) -> MetagraphSummary:
    """Build a summary from an SDK ``Metagraph`` (duck-typed for tests)."""
    neurons = list(mg.neurons)
    miners = [n for n in neurons if not n.validator_permit]
    validators = [n for n in neurons if n.validator_permit]
    incentives = [max(0.0, float(n.incentive)) for n in miners]
    stakes = [_rao(n.total_stake) for n in validators]
    identity = mg.identity if isinstance(mg.identity, dict) else {}
    raw = mg.raw if isinstance(getattr(mg, "raw", None), dict) else {}
    tao_in = raw.get("tao_in_emission")
    return MetagraphSummary(
        netuid=int(mg.netuid),
        name=str(identity.get("subnet_name") or mg.name or ""),
        symbol=str(mg.symbol or ""),
        block=int(mg.block),
        tempo=int(mg.tempo),
        registered=len(neurons),
        max_uids=int(mg.max_uids),
        validators=len(validators),
        miners=len(miners),
        miners_earning=sum(1 for x in incentives if x > 0),
        active=sum(1 for n in neurons if n.active),
        price_tao_per_alpha=float(mg.price) if mg.price is not None else None,
        tao_in_emission_per_block=_rao(tao_in) if isinstance(tao_in, int) else None,
        alpha_emitted_last_epoch=sum(_rao(n.emission) for n in neurons),
        incentive_gini=gini(incentives),
        incentive_top1_share=top_share(incentives, 1),
        incentive_top10_share=top_share(incentives, 10),
        effective_miners=effective_number(incentives),
        validator_stake_top1_share=top_share(stakes, 1),
        url=str(identity["subnet_url"]) if identity.get("subnet_url") else None,
        description=str(identity["description"]) if identity.get("description") else None,
    )


@dataclass(frozen=True)
class MetagraphFailure:
    netuid: int
    error: str


def fetch_summaries(
    netuids: Sequence[int],
    network: str = "finney",
    progress: Callable[[str], None] | None = None,
) -> tuple[list[MetagraphSummary], list[MetagraphFailure]]:
    """Read and summarise each subnet's metagraph. Failures are reported, not raised."""
    if not netuids:
        return [], []
    import bittensor as bt

    say = progress or (lambda _m: None)
    summaries: list[MetagraphSummary] = []
    failures: list[MetagraphFailure] = []
    try:
        subtensor = bt.Subtensor(network=network)
    except Exception as exc:  # unknown network, unreachable endpoint, ...
        message = f"could not connect to {network}: {type(exc).__name__}: {exc}"[:300]
        return [], [MetagraphFailure(n, message) for n in netuids]
    try:
        for i, netuid in enumerate(netuids):
            if i:
                time.sleep(_GAP_BETWEEN_SUBNETS_S)
            try:
                mg = subtensor.subnets.metagraph(netuid, commitments=False)
            except Exception as exc:  # SDK and transport errors vary; report them all
                log.warning("metagraph %s failed: %s", netuid, exc)
                failures.append(MetagraphFailure(netuid, f"{type(exc).__name__}: {exc}"[:300]))
                continue
            if mg is None:
                failures.append(MetagraphFailure(netuid, "subnet does not exist"))
                continue
            try:
                summaries.append(summarise(mg))
            except Exception as exc:  # unexpected SDK shapes must not lose the report
                failures.append(
                    MetagraphFailure(netuid, f"could not summarise: {type(exc).__name__}: {exc}")
                )
                continue
            say(f"  metagraph SN{netuid}: {summaries[-1].registered} neurons")
    finally:
        close = getattr(subtensor, "close", None)
        if callable(close):
            close()
    return summaries, failures
