"""SN64 Chutes: serverless inference on subnet 64 miners.

Open: ``GET https://api.chutes.ai/gamma/models`` (models with USD prices).
Chat: ``https://llm.chutes.ai/v1/chat/completions`` with a Chutes API key
(``CHUTES_API_KEY``, Bearer) or btauth/1 from a gamma-funded hotkey.
"""

from __future__ import annotations

from typing import Any, ClassVar

from ._openai import OpenAIChatAdapter, Prices, usd_price_blocks


class Chutes(OpenAIChatAdapter):
    """SN64 Chutes model catalog and OpenAI-compatible chat."""

    name: ClassVar[str] = "sn64_chutes"
    netuid: ClassVar[int | None] = 64
    service: ClassVar[str] = "Chutes"
    catalog_url: ClassVar[str] = "https://api.chutes.ai/gamma/models"
    chat_url: ClassVar[str] = "https://llm.chutes.ai/v1/chat/completions"
    services_document_url: ClassVar[str] = "https://api.chutes.ai/gamma/services.json"
    api_key_env: ClassVar[str | None] = "CHUTES_API_KEY"

    def parse_prices(self, payload: Any) -> Prices:
        return usd_price_blocks(payload)


ADAPTER = Chutes
