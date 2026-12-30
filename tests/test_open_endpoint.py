"""The generic ``open_endpoint`` adapter, ``<bundled>/`` task paths and
``subnetbench services --toml``. All offline: HTTP and the chain are faked."""

from __future__ import annotations

import asyncio
import json
import tomllib
from pathlib import Path
from typing import Any

import httpx
import pytest

from subnetbench import cli
from subnetbench.adapters import build_adapter
from subnetbench.cli import main
from subnetbench.config import ConfigError, load_config
from subnetbench.http import AdapterError, HostPacer, Http
from subnetbench.registry import PublishedOperation, open_endpoint_config, open_endpoint_targets
from subnetbench.results import ErrorKind
from subnetbench.tasks import Expectation, Task

ROOT = Path(__file__).resolve().parent.parent
TASK = Task(id="open-catalog", description="d", expect=Expectation(kind="conforms"))


def op(
    url: str,
    method: str = "GET",
    auth: str = "open",
    netuid: int = 91,
    op_id: str = "listModels",
    summary: str = "",
) -> PublishedOperation:
    return PublishedOperation(
        netuid=netuid,
        publisher="5Hot",
        owner=True,
        document_url="https://example.com/services.json",
        operation_id=op_id,
        method=method,
        url=url,
        auth=auth,
        summary=summary,
    )


def _http(handler: Any) -> tuple[httpx.AsyncClient, Http]:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client, Http(client, HostPacer(0, enabled=False))


def _build(options: dict[str, Any]) -> Any:
    return build_adapter("open_endpoint", options, Http(httpx.AsyncClient(), HostPacer(0)))


# --- the adapter ----------------------------------------------------------


def test_options_come_from_config_per_instance() -> None:
    a = _build({"netuid": 91, "url": "https://api.example.io/api/v1/models"})
    b = _build({"netuid": 7, "url": "https://b.example.io/", "service": "Seven"})
    assert (a.netuid, a.service, a.variant) == (91, "api.example.io", "api-v1-models")
    assert a.label == "SN91 api.example.io (api-v1-models)"
    assert a.target_id == "open-endpoint.sn91.api-v1-models"
    assert (b.netuid, b.service, b.variant, b.label) == (7, "Seven", "root", "SN7 Seven (root)")
    # Specialising one instance never changes the registered class.
    assert type(a).__mro__[1].netuid is None
    assert a.endpoints("catalog") == (("GET", "https://api.example.io/api/v1/models"),)


@pytest.mark.parametrize(
    "options",
    [
        {"netuid": 1, "url": "http://plain.example.io/x"},
        {"netuid": 1, "url": "https://user:pw@example.io/x"},
        {"netuid": 1, "url": "https://example.io/models/{model}"},
        {"netuid": 1, "url": "https://example.io:99999/x"},
        {"netuid": 1, "url": "https://example.io/x", "variant": "Bad Tag"},
        {"netuid": 1, "url": "https://example.io/x", "service": "bad\x1b[31m"},
        {"netuid": 70000, "url": "https://example.io/x"},
        {"netuid": 1, "url": "https://example.io/x", "method": "POST"},
        {"url": "https://example.io/x"},
    ],
)
def test_bad_options_are_config_errors(options: dict[str, Any]) -> None:
    with pytest.raises(ConfigError):
        _build(options)


@pytest.mark.parametrize(
    ("body", "kind"),
    [(b"[1, 2, 3]", "array"), (b'{"a": 1}', "object"), (b'"pong"', "string"), (b"null", "null")],
)
def test_any_json_answer_conforms(body: bytes, kind: str) -> None:
    async def go() -> Any:
        client, http = _http(lambda r: httpx.Response(200, content=body))
        async with client:
            adapter = build_adapter("open_endpoint", {"netuid": 1, "url": "https://x.io/p"}, http)
            return await adapter.run("catalog", TASK)

    out = asyncio.run(go())
    assert out.value["conforms"] is True and out.value["type"] == kind
    assert out.cost_usd == 0.0


@pytest.mark.parametrize(
    ("response", "kind"),
    [
        (httpx.Response(200, content=b"<html>hi</html>"), ErrorKind.INVALID_RESPONSE),
        (httpx.Response(503, json={"error": "down"}), ErrorKind.HTTP_5XX),
        (httpx.Response(302, headers={"location": "https://evil.io"}), ErrorKind.INVALID_RESPONSE),
    ],
)
def test_failures_are_classified(response: httpx.Response, kind: ErrorKind) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.method} {request.url}")
        return response

    async def go() -> None:
        client, http = _http(handler)
        async with client:
            adapter = build_adapter("open_endpoint", {"netuid": 1, "url": "https://x.io/p"}, http)
            await adapter.run("catalog", TASK)

    with pytest.raises(AdapterError) as exc:
        asyncio.run(go())
    assert exc.value.kind == kind
    assert seen == ["GET https://x.io/p"]  # one GET, no redirect followed


# --- <bundled>/ task paths ------------------------------------------------


def _write(tmp_path: Path, tasks: str) -> Path:
    path = tmp_path / "c.toml"
    path.write_text(
        f'[[suite]]\nname = "s"\ntasks = "{tasks}"\n'
        'targets = [{ adapter = "open_endpoint", '
        'options = { netuid = 1, url = "https://x.io/p" } }]\n'
    )
    return path


def test_bundled_task_path_resolves_against_the_given_roots(tmp_path: Path) -> None:
    cfg = load_config(_write(tmp_path, "<bundled>/tasks/service_catalog.toml"), [tmp_path, ROOT])
    assert cfg.suites[0].tasks == (ROOT / "tasks" / "service_catalog.toml").resolve()


@pytest.mark.parametrize(
    "tasks", ["<bundled>/tasks/nope.toml", "<bundled>/../pyproject.toml", "<bundled>/tasks"]
)
def test_bad_bundled_task_paths_are_refused(tmp_path: Path, tasks: str) -> None:
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, tasks), [ROOT])


# --- generating a config from the registry --------------------------------


def test_only_open_get_operations_without_parameters_are_kept() -> None:
    found = {
        91: [
            op("https://a.io/api/v1/models"),
            op("https://a.io/api/v1/models"),  # same URL twice: once
            op("https://a.io/api/v1/models/{id}"),  # template
            op("https://a.io/api/v1/token", method="POST"),
            op("https://a.io/api/v1/balance", auth="optional"),
            op("https://a.io/api/v1/chat", auth="hotkey"),
            op("http://a.io/plain"),
            op("https://b.io/api/v1/models"),  # same path, other host
        ],
        7: [op("https://c.io/", netuid=7)],
    }
    chosen = [(o.netuid, o.url, v) for o, v in open_endpoint_targets(found)]
    assert chosen == [
        (7, "https://c.io/", "root"),
        (91, "https://a.io/api/v1/models", "api-v1-models"),
        (91, "https://b.io/api/v1/models", "api-v1-models-2"),
    ]


def test_generated_config_is_valid_and_runnable(tmp_path: Path) -> None:
    tricky = 'https://a.io/q"uote\\path'
    found = {
        91: [op("https://a.io/api/v1/models", summary="List models # with prices"), op(tricky)],
        7: [op("https://c.io/", netuid=7, op_id="ping")],
    }
    text = open_endpoint_config(
        found, "finney", network_scrubbed=False, command="subnetbench services 7 91 --toml"
    )
    assert text is not None
    raw = tomllib.loads(text)
    urls = [t["options"]["url"] for t in raw["suite"][0]["targets"]]
    assert urls == ["https://c.io/", "https://a.io/api/v1/models", tricky]
    assert raw["metagraph"] == {"enabled": True, "network": "finney", "netuids": [7, 91]}
    path = tmp_path / "gen.toml"
    path.write_text(text)
    cfg = load_config(path, [ROOT])
    assert cfg.suites[0].tasks.name == "service_catalog.toml"
    assert "# SN91 listModels: List models # with prices" in text
    assert open_endpoint_config({91: []}, "finney", network_scrubbed=False, command="x") is None


def test_scrubbed_network_is_flagged_in_the_config() -> None:
    text = open_endpoint_config(
        {1: [op("https://a.io/x", netuid=1)]},
        "wss://node.example.io",
        network_scrubbed=True,
        command="x",
    )
    assert text is not None
    assert "Credentials were removed" in text
    assert tomllib.loads(text)["metagraph"]["network"] == "wss://node.example.io"


def _fake_read(found: dict[int, list[PublishedOperation]]) -> Any:
    async def read(netuids: Any, network: str = "finney", **_: Any) -> Any:
        return {n: found[n] for n in netuids if n in found}, []

    return read


def test_services_toml_then_run_with_gates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The documented flow: generate, run, and a dead endpoint fails the gate."""
    found = {
        91: [
            op("https://a.io/api/v1/models", op_id="listModels"),
            op("https://a.io/api/v1/pricing", op_id="getPricing"),
        ]
    }
    monkeypatch.setattr(cli, "read_registry", _fake_read(found))
    assert main(["services", "91", "--toml", "-q"]) == 0
    config = tmp_path / "sn91.toml"
    config.write_text(
        capsys.readouterr()
        .out.replace("host_min_interval_s = 1.0", "host_min_interval_s = 0")
        .replace("enabled = true", "enabled = false")
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(503, json={"error": "Failed to fetch models"})
        return httpx.Response(200, json={"prices": []})

    def client(*, timeout_s: float, user_agent: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(cli, "build_client", client)
    monkeypatch.chdir(tmp_path)
    code = main(
        ["run", "-c", str(config), "-q", "--min-availability", "0.95", "--fail-on-unpublished"]
    )
    out = capsys.readouterr().out
    assert code == 3
    assert "availability 0.00% (0 of 6) below 95.00%: SN91 a.io (api-v1-models)" in out
    assert "not published" not in out
    report = json.loads((tmp_path / "reports" / "open-endpoints" / "report.json").read_text())
    checks = {c["target_id"]: c["status"] for c in report["registry"]["checks"]}
    assert checks == {
        "open-endpoint.sn91.api-v1-models": "published",
        "open-endpoint.sn91.api-v1-pricing": "published",
    }


def test_services_toml_with_nothing_open_exits_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    found = {1: [op("https://a.io/chat", method="POST", auth="hotkey", netuid=1)]}
    monkeypatch.setattr(cli, "read_registry", _fake_read(found))
    assert main(["services", "1", "--toml", "-q"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "nothing to benchmark without a wallet" in captured.err


def test_services_toml_and_json_are_exclusive() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["services", "1", "--toml", "--json"])
    assert exc.value.code == 2
