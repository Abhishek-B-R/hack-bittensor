"""SN23 Trishool: confidential (TEE) inference on subnet 23.

Open: ``GET https://api.trishool.ai/gamma/models`` (models with USD prices).
Chat: ``https://api.trishool.ai/v1/chat/completions``, btauth/1 only.
"""

from __future__ import annotations

from typing import Any, ClassVar

from ._openai import OpenAIChatAdapter, Prices, usd_price_blocks


class Trishool(OpenAIChatAdapter):
    """SN23 Trishool model catalog and OpenAI-compatible chat."""

    name: ClassVar[str] = "sn23_trishool"
    netuid: ClassVar[int | None] = 23
    service: ClassVar[str] = "Trishool"
    catalog_url: ClassVar[str] = "https://api.trishool.ai/gamma/models"
    chat_url: ClassVar[str] = "https://api.trishool.ai/v1/chat/completions"
    services_document_url: ClassVar[str] = "https://api.trishool.ai/gamma/services.json"
    api_key_env: ClassVar[str | None] = None

    def parse_prices(self, payload: Any) -> Prices:
        return usd_price_blocks(payload)


ADAPTER = Trishool
