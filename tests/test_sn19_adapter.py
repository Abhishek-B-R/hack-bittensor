"""SN19 blockmachine adapter, replayed from a real recording.

``tests/fixtures/sn19/recording.jsonl`` was captured from the live SN19
gateway and the Opentensor entrypoint with
``subnetbench run -c tests/fixtures/sn19/config.toml --record tests/fixtures/sn19``.
Replay returns the recorded bodies and latencies, so these tests check the
adapter against what the service really sends, without network access.
The error-path tests at the end use small synthetic responses instead and say so.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from subnetbench.adapters import build_adapter
from subnetbench.config import load_config
from subnetbench.http import HostPacer, Http, Recorder, Replayer, build_client
from subnetbench.results import ErrorKind, Observation
from subnetbench.runner import SuiteResult, run_suite
from subnetbench.tasks import Expectation, Task

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "sn19"
CONFIG = FIXTURES / "config.toml"
GENESIS = "0x2f0555cc76fc2840a25a6ea3b9637146806f1f44b090c175ffde2a7e5ab36c03"


async def _replay_suite() -> SuiteResult:
    cfg = load_config(CONFIG)
    http_client = build_client(timeout_s=5, user_agent="test")
    async with http_client:
        http = Http(http_client, HostPacer(0, enabled=False), replayer=Replayer(FIXTURES))
        return await run_suite(cfg.suites[0], cfg.run, http)


@pytest.fixture(scope="module")
def suite() -> SuiteResult:
    return asyncio.run(_replay_suite())


def _sn19(suite: SuiteResult) -> list:  # type: ignore[type-arg]
    return [o for o in suite.observations if o.target_id == "sn19-blockmachine.dynamic"]


def test_every_attempt_was_answered(suite: SuiteResult) -> None:
    obs = _sn19(suite)
    assert len(obs) == 2 * 8  # 2 rounds x 8 tasks
    assert all(o.available for o in obs)
    assert all(o.latency_s is not None and 0 < o.latency_s < 5 for o in obs)


def test_known_answers_score_one(suite: SuiteResult) -> None:
    by_task: dict[str, list[Observation]] = {}
    for o in _sn19(suite):
        by_task.setdefault(o.task_id, []).append(o)
    for task in ("chain-name", "genesis-hash", "token-symbol", "evm-chain-id", "finalized-head"):
        assert [o.score for o in by_task[task]] == [1.0, 1.0], task
    assert by_task["genesis-hash"][0].value == GENESIS
    assert by_task["token-symbol"][0].value == "TAO"  # field-selected value is stored


def test_keyless_archive_limit_is_a_protocol_error(suite: SuiteResult) -> None:
    historical = [o for o in _sn19(suite) if o.task_id == "historical-block-hash"]
    for o in historical:
        assert o.available  # the gateway answered in JSON-RPC format
        assert o.score == 0.0
        assert o.error_kind is ErrorKind.PROTOCOL_ERROR
        assert o.error is not None and "10000 blocks" in o.error
    # The public archive-capable node answers the same task correctly.
    ot = [
        o
        for o in suite.observations
        if o.target_id == "opentensor-public.entrypoint" and o.task_id == "historical-block-hash"
    ]
    assert [o.score for o in ot] == [1.0, 1.0]


def test_runtime_version_consensus(suite: SuiteResult) -> None:
    obs = [o for o in suite.observations if o.task_id == "runtime-spec-version"]
    assert {o.score for o in obs} == {1.0}
    assert len({o.value for o in obs}) == 1


def test_free_tier_cost_and_pricing_fact(suite: SuiteResult) -> None:
    assert all(o.cost_usd == 0.0 for o in _sn19(suite))
    info = next(t for t in suite.targets if t.target_id == "sn19-blockmachine.dynamic")
    assert info.status == "ran"
    assert info.netuid == 19
    assert info.extra["list_price_usd_per_million_requests"] == pytest.approx(2.0)
    assert "free tier" in info.pricing_note


def test_replay_is_deterministic() -> None:
    a = asyncio.run(_replay_suite())
    b = asyncio.run(_replay_suite())
    assert [o.to_dict() for o in a.observations] == [o.to_dict() for o in b.observations]


def test_recorder_never_stores_request_headers(tmp_path: Path) -> None:
    """Record a request that carries a credential header and inspect the file."""
    secret = "sk-header-only-0123456789"

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"] == f"Bearer {secret}"
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "Bittensor"})

    async def go() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            http = Http(client, HostPacer(0, enabled=False), recorder=Recorder(tmp_path))
            await http.request(
                "POST", "https://node.example", json_body={"m": 1},
                headers={"authorization": f"Bearer {secret}"},
            )  # fmt: skip

    asyncio.run(go())
    text = (tmp_path / "recording.jsonl").read_text()
    entry = json.loads(text)
    assert "headers" not in entry
    assert secret not in text
    assert "authorization" not in text.lower()


# Synthetic error paths (not recorded traffic).

_TASK = Task(
    id="chain-name",
    request={"method": "system_chain", "params": []},
    expect=Expectation(kind="equals", value="Bittensor"),
)


def _run_with(handler: httpx.MockTransport) -> Exception | object:
    async def go() -> object:
        async with httpx.AsyncClient(transport=handler) as client:
            http = Http(client, HostPacer(0, enabled=False))
            adapter = build_adapter("sn19_blockmachine", {"region": "eu"}, http)
            try:
                return await adapter.run("jsonrpc", _TASK)
            except Exception as exc:
                return exc

    return asyncio.run(go())


@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (429, "slow down", ErrorKind.RATE_LIMITED),
        (503, "unavailable", ErrorKind.HTTP_5XX),
        (403, "forbidden", ErrorKind.HTTP_4XX),
        (200, "<html>", ErrorKind.INVALID_RESPONSE),
        (200, '{"jsonrpc": "2.0", "id": 1}', ErrorKind.INVALID_RESPONSE),
    ],
)
def test_error_classification(status: int, body: str, kind: ErrorKind) -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(status, text=body))
    result = _run_with(transport)
    assert getattr(result, "kind", None) is kind


def test_eu_region_posts_to_eu_gateway() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "Bittensor"})

    out = _run_with(httpx.MockTransport(handler))
    assert getattr(out, "value", None) == "Bittensor"
    assert str(seen[0].url) == "https://rpc-bittensor-eu.blockmachine.io"
    assert json.loads(seen[0].content) == {
        "id": 1,
        "jsonrpc": "2.0",
        "method": "system_chain",
        "params": [],
    }


def test_invalid_region_is_rejected() -> None:
    from subnetbench.config import ConfigError

    with pytest.raises(ConfigError, match="region"):
        build_adapter("sn19_blockmachine", {"region": "mars"}, Http(None, HostPacer(0)))  # type: ignore[arg-type]
