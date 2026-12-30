"""The on-chain services registry: operation matching, endpoint checks, reads
and their reporting. Offline: the SDK's discover is replaced by fakes."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

from subnetbench import cli
from subnetbench.adapters import registry as adapter_registry
from subnetbench.cli import main
from subnetbench.http import HostPacer, Http
from subnetbench.registry import (
    PublishedOperation,
    check_endpoints,
    find_operation,
    join_url,
    operations_of,
    read_registry,
    unreadable_netuids,
)
from subnetbench.report import render_html

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "sn19"
TASKS = ROOT / "tasks" / "bittensor_rpc.toml"


def op(
    url: str,
    method: str = "GET",
    auth: str = "open",
    owner: bool = True,
    op_id: str = "op",
    netuid: int = 1,
) -> PublishedOperation:
    return PublishedOperation(
        netuid=netuid,
        publisher="5Hot",
        owner=owner,
        document_url="https://example.com/services.json",
        operation_id=op_id,
        method=method,
        url=url,
        auth=auth,
    )


# Fakes shaped like bittensor.services.Published / Service / Operation.
@dataclass
class FakeOperation:
    method: str
    path: str
    api_url: str
    auth: str
    summary: str = ""


@dataclass
class FakeService:
    operations: dict[str, FakeOperation] = field(default_factory=dict)


@dataclass
class FakePublished:
    netuid: int
    hotkey: str
    url: str
    service: FakeService | None = None
    problem: str = ""
    owner: bool = False


# --- matching -------------------------------------------------------------


def test_join_url_has_one_slash() -> None:
    assert join_url("https://a.io/v1/", "/models") == "https://a.io/v1/models"
    assert join_url("https://a.io", "models") == "https://a.io/models"
    assert join_url("https://a.io/", "/") == "https://a.io"


def test_exact_match_ignores_case_trailing_slash_and_default_port() -> None:
    ops = [op("https://API.Example.com:443/v1/models/")]
    assert find_operation("get", "https://api.example.com/v1/models", ops) is ops[0]


def test_method_host_scheme_and_port_must_agree() -> None:
    ops = [op("https://api.example.com/v1/models")]
    assert find_operation("POST", "https://api.example.com/v1/models", ops) is None
    assert find_operation("GET", "https://other.example.com/v1/models", ops) is None
    assert find_operation("GET", "http://api.example.com/v1/models", ops) is None
    assert find_operation("GET", "https://api.example.com:8443/v1/models", ops) is None


def test_template_matches_one_segment_only() -> None:
    ops = [op("https://a.io/v1/models/{model}")]
    assert find_operation("GET", "https://a.io/v1/models/llama", ops) is ops[0]
    assert find_operation("GET", "https://a.io/v1/models/a/b", ops) is None
    assert find_operation("GET", "https://a.io/v1/models", ops) is None


def test_template_text_is_not_a_regex() -> None:
    ops = [op("https://a.io/v1/a.b/{x}")]
    assert find_operation("GET", "https://a.io/v1/aXb/1", ops) is None


def test_exact_beats_template_and_owner_beats_validator() -> None:
    template = op("https://a.io/v1/models/{m}", op_id="template")
    validator = op("https://a.io/v1/models/x", owner=False, op_id="validator")
    owner = op("https://a.io/v1/models/x", op_id="owner")
    assert find_operation("GET", "https://a.io/v1/models/x", [template, validator]) is validator
    assert find_operation("GET", "https://a.io/v1/models/x", [validator, owner]) is owner


@pytest.mark.parametrize("url", ["not a url", "ftp://a.io/x", "https://", "https://a.io:99999/x"])
def test_unparseable_urls_match_nothing(url: str) -> None:
    assert find_operation("GET", url, [op("https://a.io/x")]) is None


# --- endpoint checks ------------------------------------------------------


def test_check_endpoints_statuses() -> None:
    published = {
        19: [op("https://rpc.example.io", method="POST", auth="optional", netuid=19)],
        22: [],
    }
    targets = [
        ("rpc", "sn19.dynamic", 19, [("post", "https://rpc.example.io/")]),
        ("rpc", "sn19.eu", 19, [("POST", "https://rpc-eu.example.io")]),
        ("cat", "sn22", 22, [("GET", "https://x.io/stats")]),
        ("cat", "sn64", 64, [("GET", "https://y.io/models"), ("GET", "https://y.io/models")]),
    ]
    checks = check_endpoints(targets, published, {64: "timeout"})
    by_target = {(c.target_id, c.url): c for c in checks}
    assert len(checks) == 4  # the repeated sn64 endpoint is checked once
    dyn = by_target[("sn19.dynamic", "https://rpc.example.io/")]
    assert (dyn.status, dyn.auth, dyn.owner, dyn.method) == ("published", "optional", True, "POST")
    assert by_target[("sn19.eu", "https://rpc-eu.example.io")].status == "not_published"
    assert "1 operation" in by_target[("sn19.eu", "https://rpc-eu.example.io")].note
    assert "publishes no service" in by_target[("sn22", "https://x.io/stats")].note
    unknown = by_target[("sn64", "https://y.io/models")]
    assert (unknown.status, unknown.note) == ("unknown", "timeout")


def test_every_subnet_adapter_declares_endpoints() -> None:
    """A subnet adapter with no endpoints would silently escape the registry check."""
    http = Http(httpx.AsyncClient(), HostPacer(0, enabled=False))
    sample = {"open_endpoint": {"netuid": 99, "url": "https://x.io/v1/models"}}
    for name, cls in adapter_registry().items():
        options = cls.Options.model_validate(sample.get(name, {}))
        adapter = cls.specialise(options)(options=options, http=http)
        assert cls.generic or adapter.netuid == cls.netuid
        for kind in cls.kinds:
            endpoints = adapter.endpoints(kind)
            assert endpoints, f"{name} declares no endpoints for {kind}"
            for method, url in endpoints:
                assert method in ("GET", "POST") and url.startswith("https://"), (name, url)


# --- reading --------------------------------------------------------------


def test_operations_of_flattens_and_cleans_untrusted_text() -> None:
    good = FakePublished(
        19,
        "5Owner",
        "https://a.io/services.json",
        FakeService(
            {
                "listModels": FakeOperation("get", "/v1/models", "https://a.io/", "open"),
                "bad\x1b[31m": FakeOperation("POST", "/x", "https://a.io", "weird\nauth"),
            }
        ),
        owner=True,
    )
    broken = FakePublished(19, "5Val", "https://b.io/s.json", None, problem="HTTP 404\nnope")
    empty = FakePublished(19, "5Val2", "https://c.io/s.json", FakeService(), problem="no ops")
    ops, failures = operations_of([good, broken, empty], 19)
    assert [o.url for o in ops] == ["https://a.io/v1/models", "https://a.io/x"]
    assert ops[0].method == "GET" and ops[0].owner and ops[0].auth == "open"
    assert ops[1].operation_id == "bad [31m" and ops[1].auth == "weird auth"
    assert [(f.error, f.document_url) for f in failures] == [
        ("HTTP 404 nope", "https://b.io/s.json"),
        ("no ops", "https://c.io/s.json"),
    ]


def test_read_registry_reports_failures_per_subnet() -> None:
    async def discover(client: Any, netuid: int) -> list[Any]:
        if netuid == 2:
            raise RuntimeError("boom")
        if netuid == 3:
            return []
        service = FakeService({"rpc": FakeOperation("POST", "/", "https://r.io", "optional")})
        return [FakePublished(netuid, "5H", "https://r.io/s.json", service, owner=True)]

    found, failures = asyncio.run(read_registry([1, 2, 3], discover=discover, client=object()))
    assert sorted(found) == [1, 3] and found[3] == []
    assert [(f.netuid, f.error) for f in failures] == [(2, "RuntimeError: boom")]
    assert unreadable_netuids([1, 2, 3], found, failures) == {2: "RuntimeError: boom"}


def test_read_registry_times_out_without_hanging() -> None:
    async def discover(client: Any, netuid: int) -> list[Any]:
        if netuid == 2:
            await asyncio.sleep(30)
        return []

    found, failures = asyncio.run(
        read_registry([1, 2, 3], discover=discover, client=object(), timeout_s=0.2)
    )
    assert list(found) == [1]
    assert [f.netuid for f in failures] == [2, 3]
    assert all("no answer within" in f.error for f in failures)


def test_read_registry_without_a_chain_reports_every_subnet() -> None:
    found, failures = asyncio.run(read_registry([5, 6], network="ws://127.0.0.1:1", timeout_s=20))
    assert found == {}
    assert [f.netuid for f in failures] == [5, 6]


# --- CLI and report -------------------------------------------------------


def _fake_read(found: dict[int, list[PublishedOperation]]) -> Any:
    async def read(netuids: Any, network: str = "finney", **_: Any) -> Any:
        return {n: found[n] for n in netuids if n in found}, []

    return read


def _live_config(tmp_path: Path) -> Path:
    path = tmp_path / "c.toml"
    path.write_text(
        'output_dir = "out"\n[run]\nrepeats = 1\nwarmup = 0\nhost_min_interval_s = 0\n'
        f'[[suite]]\nname = "rpc"\ntasks = "{TASKS.as_posix()}"\n'
        'targets = [{ adapter = "sn19_blockmachine", options = { region = "dynamic" } },'
        ' { adapter = "sn19_blockmachine", options = { region = "eu" } },'
        ' { adapter = "opentensor_public", options = { node = "entrypoint" } }]\n'
        "[metagraph]\nenabled = false\n"
    )
    return path


def test_live_run_reports_registry_checks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def client(*, timeout_s: float, user_agent: str) -> httpx.AsyncClient:
        body = {"jsonrpc": "2.0", "id": 1, "result": "Bittensor"}
        transport = httpx.MockTransport(lambda r: httpx.Response(200, json=body))
        return httpx.AsyncClient(transport=transport)

    published = {19: [op("https://rpc.blockmachine.io", "POST", "optional", netuid=19)]}
    monkeypatch.setattr(cli, "build_client", client)
    monkeypatch.setattr(cli, "read_registry", _fake_read(published))
    out = tmp_path / "out"
    assert main(["run", "-c", str(_live_config(tmp_path)), "-o", str(out), "-q"]) == 0
    report = json.loads((out / "report.json").read_text())
    checks = {c["target_id"]: c for c in report["registry"]["checks"]}
    # The Opentensor baseline is not a subnet, so it is not checked.
    assert set(checks) == {"sn19-blockmachine.dynamic", "sn19-blockmachine.eu"}
    assert checks["sn19-blockmachine.dynamic"]["status"] == "published"
    assert checks["sn19-blockmachine.eu"]["status"] == "not_published"
    assert report["registry"]["subnets"] == [
        {"netuid": 19, "publishers": 1, "operations": 1, "open": 0, "optional": 1, "hotkey": 0}
    ]
    html = (out / "report.html").read_text()
    assert "id=registry" in html and "Published on chain" in html and "Not published" in html
    assert "1 of 2 benchmarked endpoints are operations their subnet publishes on chain" in html
    assert "not published: SN19 blockmachine RPC (eu)" in html


def test_replay_omits_registry_with_a_note(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: Any, **__: Any) -> Any:
        raise AssertionError("replay must not read the chain")

    monkeypatch.setattr(cli, "read_registry", fail)
    cfg = _live_config(tmp_path)
    cfg.write_text(
        cfg.read_text()
        .replace("repeats = 1\nwarmup = 0", "repeats = 2\nwarmup = 1")
        .replace(' { adapter = "sn19_blockmachine", options = { region = "eu" } },', "")
        .replace('name = "rpc"', 'name = "bittensor-rpc"')
    )
    out = tmp_path / "out"
    assert main(["run", "-c", str(cfg), "--replay", str(FIXTURE), "-o", str(out), "-q"]) == 0
    report = json.loads((out / "report.json").read_text())
    assert report["registry"] is None
    assert any("Registry check omitted" in n for n in report["meta"]["notes"])


def test_no_registry_flag_skips_the_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def client(*, timeout_s: float, user_agent: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503)))

    def fail(*_: Any, **__: Any) -> Any:
        raise AssertionError("--no-registry must not read the chain")

    monkeypatch.setattr(cli, "build_client", client)
    monkeypatch.setattr(cli, "read_registry", fail)
    out = tmp_path / "out"
    main(["run", "-c", str(_live_config(tmp_path)), "-o", str(out), "-q", "--no-registry"])
    assert json.loads((out / "report.json").read_text())["registry"] is None


def test_services_command_json_and_open_filter(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    found = {
        64: [
            op("https://a.io/models", auth="open", netuid=64, op_id="list"),
            op("https://a.io/chat", "POST", auth="hotkey", netuid=64, op_id="chat"),
        ]
    }
    monkeypatch.setattr(cli, "read_registry", _fake_read(found))
    assert main(["services", "64", "--open", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [o["operation_id"] for o in data["services"]["64"]] == ["list"]
    assert main(["services", "64"]) == 0
    text = capsys.readouterr().out
    assert "hotkey   POST   https://a.io/chat  (chat)" in text
    assert main(["services", "99", "--json"]) == 1


def test_services_command_names_subnets_without_services(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    found = {1: [], 2: [op("https://a.io/chat", "POST", auth="hotkey", netuid=2)]}
    monkeypatch.setattr(cli, "read_registry", _fake_read(found))
    assert main(["services", "1", "2", "--open", "-q"]) == 0
    text = capsys.readouterr().out
    assert "SN1: publishes no service on chain" not in text
    assert "SN1: publishes no operation without a wallet" in text
    assert "SN2: publishes no operation without a wallet" in text
    assert main(["services", "1", "-q"]) == 0
    assert "SN1: publishes no service on chain" in capsys.readouterr().out


@pytest.mark.parametrize("args", [["services", "70000"], ["services", "1", "--network", "nope"]])
def test_services_command_validates_arguments(args: list[str]) -> None:
    assert main(args) == 2


def test_registry_section_escapes_untrusted_text() -> None:
    src = json.loads((ROOT / "reports" / "sample" / "report.json").read_text(encoding="utf-8"))
    evil = "<script>alert(1)</script>"
    src["registry"] = {
        "network": evil,
        "checks": [
            {
                "netuid": 1,
                "target_id": evil,
                "method": "GET",
                "url": evil,
                "status": "published",
                "operation_id": evil,
                "auth": evil,
                "owner": False,
                "note": "",
            },
            {
                "netuid": 1,
                "target_id": "t",
                "method": "GET",
                "url": "u",
                "status": evil,
                "note": evil,
            },
        ],
        "subnets": [{"netuid": evil, "operations": 1, "open": 1}],
        "failures": [{"netuid": 1, "error": evil, "document_url": evil}],
    }
    html = render_html(src)
    assert evil not in html
    assert "&lt;script&gt;" in html


def test_registry_section_checks_only_targets_that_ran(monkeypatch: pytest.MonkeyPatch) -> None:
    from subnetbench.results import TargetInfo
    from subnetbench.runner import SuiteResult

    def target(tid: str, netuid: int | None, status: str) -> TargetInfo:
        return TargetInfo(
            target_id=tid, adapter=tid, netuid=netuid, label=tid, description="",
            pricing_note="", status=status, endpoints=(("GET", f"https://{tid}.io/x"),),
        )  # fmt: skip

    read: list[list[int]] = []

    async def fake(netuids: Any, network: str = "finney", **_: Any) -> Any:
        read.append(list(netuids))
        return {n: [] for n in netuids}, []

    monkeypatch.setattr(cli, "read_registry", fake)
    suite = SuiteResult(
        name="chat", kind="chat", description="", repeats=1, tasks=[],
        targets=[target("a", 1, "ran"), target("b", 2, "skipped"), target("c", None, "ran")],
    )  # fmt: skip
    section = cli._registry_section([suite], "finney", lambda _m: None)
    assert section is not None and read == [[1]]
    assert [c["target_id"] for c in section["checks"]] == ["a"]
    skipped_only = SuiteResult(
        name="chat", kind="chat", description="", repeats=1, tasks=[],
        targets=[target("b", 2, "skipped")],
    )  # fmt: skip
    assert cli._registry_section([skipped_only], "finney", lambda _m: None) is None
    assert read == [[1]]
