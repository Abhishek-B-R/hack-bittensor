"""SN22 Desearch: web and social search on subnet 22.

Open: ``GET https://api.desearch.ai/network/stats`` reports public network
counters. Search itself needs an API key or btauth and is not benchmarked.
"""

from __future__ import annotations

from typing import Any, ClassVar

from ..tasks import SuiteKind
from ._catalog import CatalogAdapter

_COUNTERS = ("total_searchable_pages", "searches_completed_today", "urls_crawled_today")


class Desearch(CatalogAdapter):
    """SN22 Desearch public network statistics."""

    name: ClassVar[str] = "sn22_desearch"
    netuid: ClassVar[int | None] = 22
    service: ClassVar[str] = "Desearch"
    kinds: ClassVar[frozenset[SuiteKind]] = frozenset({"catalog"})
    catalog_url: ClassVar[str] = "https://api.desearch.ai/network/stats"

    def summarise(self, payload: Any) -> dict[str, Any]:
        counters = {k: payload.get(k) for k in _COUNTERS}
        valid = all(
            isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in counters.values()
        )
        kind = payload.get("telemetry_kind")
        self.facts["telemetry_kind"] = kind[:64] if isinstance(kind, str) else None
        return {"conforms": valid and isinstance(payload.get("updated_at"), str)}

    @property
    def pricing_note(self) -> str:
        return "Stats endpoint is free. Search is billed per call."


ADAPTER = Desearch
