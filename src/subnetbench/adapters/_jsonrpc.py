"""Shared base for JSON-RPC 2.0 over HTTP POST."""

from __future__ import annotations

from abc import abstractmethod
from typing import Any, ClassVar

from ..config import ConfigError
from ..http import AdapterError, parse_json
from ..results import ErrorKind
from ..tasks import SuiteKind, Task
from .base import Adapter, AdapterOutput


def jsonrpc_call(task: Task) -> dict[str, Any]:
    """The JSON-RPC envelope for a task: ``request = {method, params}``."""
    method = task.request.get("method")
    params = task.request.get("params", [])
    if not isinstance(method, str) or not method:
        raise ConfigError(f"task {task.id!r}: request.method must be a non-empty string")
    if not isinstance(params, list | dict):
        raise ConfigError(f"task {task.id!r}: request.params must be a list or table")
    # A constant id keeps request bodies identical, which replay relies on.
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}


class JsonRpcAdapter(Adapter):
    kinds: ClassVar[frozenset[SuiteKind]] = frozenset({"jsonrpc"})

    @property
    @abstractmethod
    def endpoint(self) -> str:
        """HTTPS URL that accepts JSON-RPC POSTs."""

    def endpoints(self, kind: SuiteKind) -> tuple[tuple[str, str], ...]:
        return (("POST", self.endpoint),)

    def cost_usd(self) -> float | None:
        """Money charged per request. Free endpoints return 0.0."""
        return 0.0

    async def run(self, kind: SuiteKind, task: Task) -> AdapterOutput:
        timed = await self.http.request("POST", self.endpoint, json_body=jsonrpc_call(task))
        data = parse_json(timed)
        error = data.get("error") if isinstance(data, dict) else None
        if not isinstance(data, dict) or ("result" not in data and error is None):
            raise AdapterError(
                ErrorKind.INVALID_RESPONSE, "not a JSON-RPC 2.0 response", timed.latency_s
            )
        if error is not None:  # some gateways send "error": null alongside a result
            err = error if isinstance(error, dict) else {}
            raise AdapterError(
                ErrorKind.PROTOCOL_ERROR,
                f"JSON-RPC error {err.get('code')}: {err.get('message')}",
                timed.latency_s,
            )
        return AdapterOutput(data["result"], timed.latency_s, self.cost_usd())
