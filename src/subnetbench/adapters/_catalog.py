"""Shared base for open (unauthenticated) catalog or status endpoints.

These are the operations a subnet's on-chain services document marks
``open``: anyone can call them without a wallet or key. The benchmark
measures their availability and latency, and checks the payload against the
documented shape ("conforms"). Published prices are kept in ``facts``.
"""

from __future__ import annotations

import math
from abc import abstractmethod
from typing import Any, ClassVar

from ..http import AdapterError
from ..results import ErrorKind
from ..tasks import SuiteKind, Task
from .base import Adapter, AdapterOutput


class CatalogAdapter(Adapter):
    kinds: ClassVar[frozenset[SuiteKind]] = frozenset({"catalog"})
    #: Open endpoint to fetch.
    catalog_url: ClassVar[str]

    @abstractmethod
    def summarise(self, payload: Any) -> dict[str, Any]:
        """Small summary of the payload. Must contain a boolean ``conforms`` key."""

    def endpoints(self, kind: SuiteKind) -> tuple[tuple[str, str], ...]:
        return (("GET", self.catalog_url),)

    async def fetch_catalog(self) -> tuple[dict[str, Any], float]:
        payload, latency = await self.http.get_json(self.catalog_url)
        try:
            summary = self.summarise(payload)
        except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError) as exc:
            summary = {"conforms": False, "problem": f"{type(exc).__name__}: {exc}"[:200]}
        if not isinstance(summary.get("conforms"), bool):
            raise AdapterError(
                ErrorKind.INVALID_RESPONSE, "summarise() did not report conforms", latency
            )
        return summary, latency

    async def run(self, kind: SuiteKind, task: Task) -> AdapterOutput:
        summary, latency = await self.fetch_catalog()
        return AdapterOutput(summary, latency, 0.0)


#: Upper bound on a raw price value. SayGM quotes nano-dollars per 1M tokens,
#: so real values reach ~1e9; anything near 1e15 is not a real price.
MAX_PRICE = 1e15


def as_float(value: Any) -> float | None:
    """Parse a price: a finite, non-negative number or numeric string, else ``None``.

    Prices above :data:`MAX_PRICE` (USD per 1M tokens, or the adapter's unit
    before conversion) are rejected as nonsense rather than trusted.
    """
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        result = float(value)
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(result) or result < 0 or result > MAX_PRICE:
        return None
    return result
