"""SN91 Ephemeris: time-series forecasting models on subnet 91.

Open: ``GET https://api.cascade.industries/api/v1/models`` lists the
forecasting models with health flags and published skill metrics. Paid
forecasts are not part of this harness.
"""

from __future__ import annotations

from typing import Any, ClassVar

from ..tasks import SuiteKind
from ._catalog import CatalogAdapter


class Ephemeris(CatalogAdapter):
    """SN91 Ephemeris forecasting model catalog."""

    name: ClassVar[str] = "sn91_ephemeris"
    netuid: ClassVar[int | None] = 91
    service: ClassVar[str] = "Ephemeris"
    kinds: ClassVar[frozenset[SuiteKind]] = frozenset({"catalog"})
    catalog_url: ClassVar[str] = "https://api.cascade.industries/api/v1/models"

    def summarise(self, payload: Any) -> dict[str, Any]:
        models = [m for m in payload if isinstance(m, dict)]
        named = all(isinstance(m.get("name"), str) and m["name"] for m in models)
        flagged = all(isinstance(m.get("healthy"), bool) for m in models)
        healthy = sum(1 for m in models if m.get("healthy") is True and m.get("enabled") is True)
        self.facts["healthy_models"] = sorted(
            m["name"] for m in models if m.get("healthy") is True and isinstance(m.get("name"), str)
        )
        return {
            "conforms": bool(models) and named and flagged,
            "models": len(models),
            "healthy_models": healthy,
        }

    @property
    def pricing_note(self) -> str:
        return "Catalog is free. Forecasts are billed in credits."


ADAPTER = Ephemeris
