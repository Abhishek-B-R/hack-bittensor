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

    async def fetch_catalog(self) -> tuple[dict[str, Any], float]:
        payload, latency = await self.http.get_json(self.catalog_url)
        try:
            summary = self.summarise(payload)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            summary = {"conforms": False, "problem": f"{type(exc).__name__}: {exc}"[:200]}
        if not isinstance(summary.get("conforms"), bool):
            raise AdapterError(
                ErrorKind.INVALID_RESPONSE, "summarise() did not report conforms", latency
            )
        return summary, latency

    async def run(self, kind: SuiteKind, task: Task) -> AdapterOutput:
        summary, latency = await self.fetch_catalog()
        return AdapterOutput(summary, latency, 0.0)


def as_float(value: Any) -> float | None:
    """Parse a finite price that may be a number or a numeric string."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        result = float(value)
    elif isinstance(value, str):
        try:
            result = float(value)
        except ValueError:
            return None
    else:
        return None
    return result if math.isfinite(result) else None
