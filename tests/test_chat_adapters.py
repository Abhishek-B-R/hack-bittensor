"""Chat adapter behaviour with synthetic responses (no network, no real keys)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from subnetbench.adapters import MissingCredentials, SkipTarget, build_adapter, registry
from subnetbench.http import HostPacer, Http
from subnetbench.tasks import Expectation, Task

TASK = Task(
    id="arith",
    request={"system": "Number only.", "prompt": "What is 2 + 2?"},
    expect=Expectation(kind="number", value=4),
)
ENGY_CATALOG = {
    "data": [
        {"id": "m-1", "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
        {"id": "m-2", "pricing": {"prompt": "x", "completion": "0.1"}},
    ]
}


def _http(handler: Any) -> tuple[httpx.AsyncClient, Http]:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client, Http(client, HostPacer(0, enabled=False))


def test_every_builtin_adapter_is_registered_once() -> None:
    names = set(registry())
    assert {"sn19_blockmachine", "sn64_chutes", "sn53_engy", "opentensor_public"} <= names
    assert all(n.startswith(("sn", "opentensor")) for n in names)


def test_chat_without_credentials_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENGY_API_KEY", raising=False)
    monkeypatch.delenv("SUBNETBENCH_WALLET_NAME", raising=False)

    def handler(req: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected without credentials")

    async def go() -> None:
        client, http = _http(handler)
        async with client:
            adapter = build_adapter("sn53_engy", {"model": "m-1"}, http)
            with pytest.raises(MissingCredentials, match="ENGY_API_KEY"):
                await adapter.prepare("chat")

    asyncio.run(go())


def test_btauth_only_adapter_names_wallet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SUBNETBENCH_WALLET_NAME", raising=False)

    async def go() -> None:
        client, http = _http(lambda r: httpx.Response(500))
        async with client:
            adapter = build_adapter("sn23_trishool", {"model": "x"}, http)
            with pytest.raises(MissingCredentials, match="SUBNETBENCH_WALLET_NAME"):
                await adapter.prepare("chat")

    asyncio.run(go())


def test_bearer_chat_cost_and_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENGY_API_KEY", "sk-engy-test")
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.method == "GET":
            return httpx.Response(200, json=ENGY_CATALOG)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "4"}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
            },
        )

    async def go() -> Any:
        client, http = _http(handler)
        async with client:
            adapter = build_adapter("sn53_engy", {"model": "m-1"}, http)
            await adapter.prepare("chat")
            return await adapter.run("chat", TASK)

    out = asyncio.run(go())
    assert out.value == "4"
    # 1000 * $1/M + 500 * $2/M
    assert out.cost_usd == pytest.approx(0.002)
    post = seen[-1]
    assert post.headers["authorization"] == "Bearer sk-engy-test"
    body = json.loads(post.content)
    assert body["model"] == "m-1"
    assert body["messages"][0] == {"role": "system", "content": "Number only."}


def test_unknown_model_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENGY_API_KEY", "sk-engy-test")

    async def go() -> None:
        client, http = _http(lambda r: httpx.Response(200, json=ENGY_CATALOG))
        async with client:
            adapter = build_adapter("sn53_engy", {"model": "not-listed"}, http)
            with pytest.raises(SkipTarget, match="not in the engy catalog"):
                await adapter.prepare("chat")

    asyncio.run(go())


def test_catalog_summary_flags_bad_payload() -> None:
    async def go() -> Any:
        client, http = _http(lambda r: httpx.Response(200, json={"unexpected": True}))
        async with client:
            adapter = build_adapter("sn64_chutes", {}, http)
            return await adapter.run("catalog", TASK)

    out = asyncio.run(go())
    assert out.value["conforms"] is False
