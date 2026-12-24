"""Shared base for subnets that sell OpenAI-compatible chat completions.

Each such subnet also publishes an open model catalog with USD prices, so
the same adapter serves the ``catalog`` suite (free) and the ``chat`` suite
(needs an API key or a gamma-funded hotkey).
"""

from __future__ import annotations

import math
import os
from abc import abstractmethod
from typing import Any, ClassVar, Literal, TypeGuard
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from ..config import ConfigError
from ..http import AdapterError, encode_json, parse_json
from ..results import ErrorKind
from ..tasks import SuiteKind, Task
from . import _btauth
from ._catalog import CatalogAdapter, as_float
from .base import AdapterOutput, MissingCredentials, SkipTarget

_MAX_TOKENS_PER_ATTEMPT = 10_000_000
#: Real catalogs list a few hundred models at most.
_MAX_PRICED_MODELS_KEPT = 1000


def _valid_token_count(value: Any) -> TypeGuard[int]:
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= _MAX_TOKENS_PER_ATTEMPT
    )


class ChatOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model: str | None = Field(None, description="Model id from the subnet's catalog.")
    auth: Literal["auto", "bearer", "btauth"] = "auto"
    max_tokens: int = Field(64, ge=1, le=4096)
    temperature: float = Field(0.0, ge=0.0, le=2.0)


Prices = dict[str, tuple[float, float]]  # model id -> (input, output) USD per 1M tokens


def usd_price_blocks(payload: Any) -> Prices:
    """Prices from entries shaped ``{"id", "price": {"input": {"usd"}, "output": {"usd"}}}``."""
    prices: Prices = {}
    for m in payload["data"]:
        price = m.get("price") if isinstance(m, dict) else None
        if not isinstance(price, dict):
            continue
        inp = as_float((price.get("input") or {}).get("usd"))
        out = as_float((price.get("output") or {}).get("usd"))
        if isinstance(m.get("id"), str) and inp is not None and out is not None:
            prices[m["id"]] = (inp, out)
    return prices


class OpenAIChatAdapter(CatalogAdapter):
    kinds: ClassVar[frozenset[SuiteKind]] = frozenset({"catalog", "chat"})
    Options: ClassVar[type[BaseModel]] = ChatOptions

    chat_url: ClassVar[str]
    services_document_url: ClassVar[str]
    #: Environment variable holding a Bearer API key, or None if only btauth works.
    api_key_env: ClassVar[str | None] = None

    _auth_mode: Literal["bearer", "btauth", "replay"] | None = None
    _wallet: Any = None
    _receiver: str | None = None
    _catalog_ids: frozenset[str] = frozenset()

    @property
    def chat_options(self) -> ChatOptions:
        assert isinstance(self.options, ChatOptions)
        return self.options

    @property
    def variant(self) -> str | None:
        return self.chat_options.model

    @abstractmethod
    def parse_prices(self, payload: Any) -> Prices:
        """Model prices from the catalog payload (models without prices are left out)."""

    def model_ids(self, payload: Any) -> list[Any]:
        """All model ids in an OpenAI-style ``{"data": [{"id": ...}]}`` catalog."""
        return [m.get("id") for m in payload["data"] if isinstance(m, dict)]

    @property
    def pricing_note(self) -> str:
        return "Catalog is free. Chat is billed per token at the catalog price."

    def endpoints(self, kind: SuiteKind) -> tuple[tuple[str, str], ...]:
        catalog = (("GET", self.catalog_url),)
        return (*catalog, ("POST", self.chat_url)) if kind == "chat" else catalog

    def summarise(self, payload: Any) -> dict[str, Any]:
        ids = self.model_ids(payload)
        prices = self.parse_prices(payload)
        self._catalog_ids = frozenset(i for i in ids if isinstance(i, str))
        # Bound what goes into the report: a hostile or broken catalog with
        # huge numbers of models must not balloon report.json.
        kept = sorted(prices)[:_MAX_PRICED_MODELS_KEPT]
        model = self.chat_options.model
        if model in prices and model not in kept:
            kept.append(model)
        self.facts["prices_usd_per_mtok"] = {
            m: {"input": prices[m][0], "output": prices[m][1]} for m in sorted(kept)
        }
        if len(kept) < len(prices):
            self.facts["prices_omitted"] = len(prices) - len(kept)
        summary: dict[str, Any] = {
            "conforms": bool(ids) and all(isinstance(i, str) and i for i in ids) and bool(prices),
            "models": len(ids),
            "priced_models": len(prices),
        }
        if prices:
            summary["min_input_usd_per_mtok"] = min(p[0] for p in prices.values())
        return summary

    async def prepare(self, kind: SuiteKind) -> None:
        if kind != "chat":
            return
        model = self.chat_options.model
        if not model:
            raise ConfigError(f"{self.name}: the chat suite needs options.model")
        auth = self.chat_options.auth
        key_present = bool(self.api_key_env and os.environ.get(self.api_key_env))
        if self.http.replayer is not None:
            # Recordings hold no headers, so replay needs no credentials. A
            # btauth run read the services document first; replay it in turn.
            self._auth_mode = "replay"
            if self.http.replayer.has_pending(self.services_document_url):
                await self.http.get_json(self.services_document_url)
        elif auth in ("auto", "bearer") and key_present:
            self._auth_mode = "bearer"
            assert self.api_key_env is not None
            self.http.register_secret(os.environ[self.api_key_env])
        elif auth in ("auto", "btauth") and _btauth.wallet_configured():
            self._auth_mode = "btauth"
            doc, _ = await self.http.get_json(self.services_document_url)
            try:
                self._receiver = _btauth.publisher_hotkey(doc)
            except ValueError as exc:
                raise SkipTarget(f"{self.service} services document: {exc}") from exc
            try:
                self._wallet = _btauth.load_wallet()
                _btauth.check_wallet(self._wallet, self._receiver)
            except Exception as exc:  # the SDK raises several types for bad wallets
                detail = str(exc)
                custom_path = os.environ.get(_btauth.WALLET_PATH_ENV)
                if custom_path:  # keep the machine's layout out of reports
                    detail = detail.replace(os.path.expanduser(custom_path), "<wallet path>")
                    detail = detail.replace(custom_path, "<wallet path>")
                raise MissingCredentials(
                    f"wallet {os.environ.get(_btauth.WALLET_NAME_ENV)!r} cannot sign: "
                    f"{type(exc).__name__}: {detail}"[:300]
                ) from exc
        else:
            how = []
            if self.api_key_env and auth != "btauth":
                how.append(f"set {self.api_key_env}")
            if auth != "bearer":
                how.append(f"set {_btauth.WALLET_NAME_ENV} to a gamma-funded wallet")
            raise MissingCredentials(" or ".join(how) or "no usable auth mode")
        # The catalog gives prices for cost accounting and confirms the model exists.
        # A catalog outage is not fatal (cost becomes unknown); a missing model is.
        try:
            await self.fetch_catalog()
        except AdapterError:
            self.facts.pop("prices_usd_per_mtok", None)
            return
        if model not in self._catalog_ids:
            raise SkipTarget(f"model {model!r} is not in the {self.service} catalog")

    def _headers(self, body: bytes) -> dict[str, str]:
        if self._auth_mode == "replay":
            return {}
        if self._auth_mode == "bearer":
            assert self.api_key_env is not None
            return {"authorization": f"Bearer {os.environ[self.api_key_env]}"}
        if self._auth_mode == "btauth":
            assert self._receiver is not None
            parts = urlsplit(self.chat_url)
            target = parts.path + (f"?{parts.query}" if parts.query else "")
            return _btauth.sign_headers(
                self._wallet, method="POST", path=target, body=body, receiver=self._receiver
            )
        raise RuntimeError("prepare() was not called for the chat suite")

    def _cost(self, usage: Any) -> float | None:
        """Estimated cost at the catalog's list price; ``None`` when not computable.

        Token counts must be plain non-negative integers within a sane bound,
        so a service cannot produce negative, boolean or overflowing costs.
        """
        prices = self.facts.get("prices_usd_per_mtok", {}).get(self.chat_options.model)
        if not prices or not isinstance(usage, dict):
            return None
        prompt = usage.get("prompt_tokens")
        completion = usage.get("completion_tokens")
        if not (_valid_token_count(prompt) and _valid_token_count(completion)):
            return None
        total = prompt * float(prices["input"]) + completion * float(prices["output"])
        cost = total / 1_000_000
        return cost if math.isfinite(cost) else None

    async def run(self, kind: SuiteKind, task: Task) -> AdapterOutput:
        if kind == "catalog":
            return await super().run(kind, task)
        prompt = task.request.get("prompt")
        if not isinstance(prompt, str) or not prompt:
            raise ConfigError(f"task {task.id!r}: request.prompt must be a non-empty string")
        messages = []
        system = task.request.get("system")
        if isinstance(system, str) and system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        body = encode_json(
            {
                "model": self.chat_options.model,
                "messages": messages,
                "max_tokens": self.chat_options.max_tokens,
                "temperature": self.chat_options.temperature,
                "stream": False,
            }
        )
        headers = {"content-type": "application/json", **self._headers(body)}
        timed = await self.http.request("POST", self.chat_url, content=body, headers=headers)
        data = parse_json(timed)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AdapterError(
                ErrorKind.INVALID_RESPONSE, "no choices[0].message.content", timed.latency_s
            ) from exc
        if not isinstance(content, str):
            raise AdapterError(ErrorKind.INVALID_RESPONSE, "content is not text", timed.latency_s)
        return AdapterOutput(content, timed.latency_s, self._cost(data.get("usage")))
