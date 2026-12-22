"""SN53 engy: inference on subnet 53.

Open: ``GET https://api.engy.ai/v1/models``; prices are USD per token
(OpenRouter style ``pricing.prompt`` / ``pricing.completion``).
Chat: ``https://api.engy.ai/v1/chat/completions`` with an engy API key
(``ENGY_API_KEY``, Bearer) or btauth/1.
"""

from __future__ import annotations

from typing import Any, ClassVar

from ._catalog import as_float
from ._openai import OpenAIChatAdapter, Prices

_PER_MILLION = 1_000_000


class Engy(OpenAIChatAdapter):
    """SN53 engy model catalog and OpenAI-compatible chat."""

    name: ClassVar[str] = "sn53_engy"
    netuid: ClassVar[int | None] = 53
    service: ClassVar[str] = "engy"
    catalog_url: ClassVar[str] = "https://api.engy.ai/v1/models"
    chat_url: ClassVar[str] = "https://api.engy.ai/v1/chat/completions"
    services_document_url: ClassVar[str] = "https://engy.ai/services.json"
    api_key_env: ClassVar[str | None] = "ENGY_API_KEY"

    def parse_prices(self, payload: Any) -> Prices:
        prices: Prices = {}
        for m in payload["data"]:
            pricing = m.get("pricing") if isinstance(m, dict) else None
            if not isinstance(pricing, dict):
                continue
            inp = as_float(pricing.get("prompt"))
            out = as_float(pricing.get("completion"))
            if isinstance(m.get("id"), str) and inp is not None and out is not None:
                prices[m["id"]] = (inp * _PER_MILLION, out * _PER_MILLION)
        return prices


ADAPTER = Engy
