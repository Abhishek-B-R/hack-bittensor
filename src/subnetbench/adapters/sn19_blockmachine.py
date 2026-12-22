"""SN19 blockmachine: Bittensor chain JSON-RPC served by subnet 19 miners.

Keyless requests use the free tier: per https://blockmachine.io/llms.txt and
the on-chain services document, unsigned calls are not gamma-billed, are
limited to the most recent 10,000 blocks, and draw on a small monthly quota.
Regions: ``dynamic`` (nearest), ``eu`` (Gravelines) and ``us-east`` (Virginia).
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict

from ..http import AdapterError
from ..tasks import SuiteKind
from ._catalog import as_float
from ._jsonrpc import JsonRpcAdapter

ENDPOINTS = {
    "dynamic": "https://rpc.blockmachine.io",
    "eu": "https://rpc-bittensor-eu.blockmachine.io",
    "us-east": "https://rpc-bittensor-us-east.blockmachine.io",
}
PRICING_URL = "https://blockmachine.io/pricing.json"


class BlockmachineOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    region: Literal["dynamic", "eu", "us-east"] = "dynamic"


def list_price_per_mru(pricing: Any) -> float | None:
    """Entry-tier USD price per 1M request units from pricing.json."""
    tiers = pricing.get("tiers") if isinstance(pricing, dict) else None
    if not isinstance(tiers, list) or not tiers or not isinstance(tiers[0], dict):
        return None
    return as_float(tiers[0].get("price_per_1m_ru_usd"))


class Blockmachine(JsonRpcAdapter):
    """SN19 blockmachine Bittensor RPC gateway (keyless free tier)."""

    name: ClassVar[str] = "sn19_blockmachine"
    netuid: ClassVar[int | None] = 19
    service: ClassVar[str] = "blockmachine RPC"
    Options: ClassVar[type[BaseModel]] = BlockmachineOptions

    @property
    def region(self) -> str:
        assert isinstance(self.options, BlockmachineOptions)
        return self.options.region

    @property
    def variant(self) -> str | None:
        return self.region

    @property
    def endpoint(self) -> str:
        return ENDPOINTS[self.region]

    async def prepare(self, kind: SuiteKind) -> None:
        try:
            pricing, _ = await self.http.get_json(PRICING_URL)
        except AdapterError:
            return
        price = list_price_per_mru(pricing)
        if price is not None:
            self.facts["list_price_usd_per_million_requests"] = price

    @property
    def pricing_note(self) -> str:
        price = self.facts.get("list_price_usd_per_million_requests")
        paid = f"; paid tier list price ${price:g} per 1M requests" if price is not None else ""
        return f"Keyless free tier, charged $0{paid}."


ADAPTER = Blockmachine
