"""Opentensor Foundation public Subtensor nodes (baseline, not a subnet).

The free public endpoints listed in https://bittensor.com/docs/concepts/network.
They are rate limited to roughly one request per second per IP, and lite
nodes keep only recent state. Included so SN19's RPC can be compared with
what every developer gets by default.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict

from ._jsonrpc import JsonRpcAdapter

NODES = {
    "entrypoint": "https://entrypoint-finney.opentensor.ai",
    "lite": "https://lite.chain.opentensor.ai",
    "archive": "https://archive.chain.opentensor.ai",
}


class OpentensorOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    node: Literal["entrypoint", "lite", "archive"] = "entrypoint"


class OpentensorPublic(JsonRpcAdapter):
    """Public Opentensor Subtensor node over HTTP JSON-RPC."""

    name: ClassVar[str] = "opentensor_public"
    netuid: ClassVar[int | None] = None
    service: ClassVar[str] = "Opentensor public node"
    Options: ClassVar[type[BaseModel]] = OpentensorOptions

    @property
    def node(self) -> str:
        assert isinstance(self.options, OpentensorOptions)
        return self.options.node

    @property
    def variant(self) -> str | None:
        return self.node

    @property
    def endpoint(self) -> str:
        return NODES[self.node]

    @property
    def pricing_note(self) -> str:
        return "Free public node; about 1 request/s per IP."


ADAPTER = OpentensorPublic
