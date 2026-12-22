"""SN28 SayGM: an inference gateway sold through subnet 28.

Open: ``GET https://api.saygm.com/v1/models``; prices are in nano-dollars per
1M tokens (``pricing.dimensions.input_per_mtok_ndollars``).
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
        prices: Prices = {}
        for m in payload["data"]:
            pricing = m.get("pricing") if isinstance(m, dict) else None
            dims = pricing.get("dimensions") if isinstance(pricing, dict) else None
            if not isinstance(dims, dict):
                continue
            inp = as_float(dims.get("input_per_mtok_ndollars"))
            out = as_float(dims.get("output_per_mtok_ndollars"))
            if isinstance(m.get("id"), str) and inp is not None and out is not None:
                prices[m["id"]] = (inp * _NANO, out * _NANO)
        return prices


ADAPTER = SayGM
