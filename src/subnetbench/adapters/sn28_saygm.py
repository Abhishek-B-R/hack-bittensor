"""SN28 SayGM: an inference gateway sold through subnet 28.

Open: ``GET https://api.saygm.com/v1/models``; prices are in nano-dollars per
1M tokens. Published retail (``price_range.ceiling``) is used; ``pricing``
is only the cheapest route.
Chat: ``https://api.saygm.com/v1/chat/completions``, btauth/1 only.
"""

from __future__ import annotations

from typing import Any, ClassVar

from ._catalog import as_float
from ._openai import OpenAIChatAdapter, Prices

_NANO = 1e-9


class SayGM(OpenAIChatAdapter):
    """SN28 SayGM model catalog and OpenAI-compatible chat."""

    name: ClassVar[str] = "sn28_saygm"
    netuid: ClassVar[int | None] = 28
    service: ClassVar[str] = "SayGM"
    catalog_url: ClassVar[str] = "https://api.saygm.com/v1/models"
    chat_url: ClassVar[str] = "https://api.saygm.com/v1/chat/completions"
    services_document_url: ClassVar[str] = "https://saygm.com/gamma/services.json"
    api_key_env: ClassVar[str | None] = None

    def parse_prices(self, payload: Any) -> Prices:
        """Published retail prices (``price_range.ceiling``).

        ``pricing`` holds the cheapest eligible route, a floor that can be
        less than half of retail; the other subnets publish list prices, so
        retail is the comparable figure. Older payloads without
        ``price_range`` fall back to ``pricing``.
        """
        prices: Prices = {}
        for m in payload["data"]:
            if not isinstance(m, dict):
                continue
            dims = _retail_dimensions(m)
            if dims is None:
                continue
            inp = as_float(dims.get("input_per_mtok_ndollars"))
            out = as_float(dims.get("output_per_mtok_ndollars"))
            if isinstance(m.get("id"), str) and inp is not None and out is not None:
                prices[m["id"]] = (inp * _NANO, out * _NANO)
        return prices


def _retail_dimensions(model: dict[str, Any]) -> dict[str, Any] | None:
    price_range = model.get("price_range")
    ceiling = price_range.get("ceiling") if isinstance(price_range, dict) else None
    if isinstance(ceiling, dict) and isinstance(ceiling.get("dimensions"), dict):
        dims: dict[str, Any] = ceiling["dimensions"]
        return dims
    pricing = model.get("pricing")
    fallback = pricing.get("dimensions") if isinstance(pricing, dict) else None
    return fallback if isinstance(fallback, dict) else None


ADAPTER = SayGM
