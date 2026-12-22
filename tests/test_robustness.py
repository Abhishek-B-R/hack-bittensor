"""Hostile and broken inputs: services, recordings, chain data and reports."""

from __future__ import annotations

import asyncio
import base64
import gzip
import json
import math
import zlib
from pathlib import Path
from typing import Any

import httpx
import pytest

from subnetbench.adapters import build_adapter
from subnetbench.adapters._catalog import as_float
from subnetbench.adapters._openai import OpenAIChatAdapter
from subnetbench.analysis import AnalysisSettings, Metric, analyse
from subnetbench.cli import _plain, main
from subnetbench.config import ConfigError, RunSettings, SuiteConfig, TargetConfig
from subnetbench.http import (
    HostPacer,
    Http,
    Recorder,
    Replayer,
    ResponseRejected,
    ResponseTooLarge,
    _BoundedDecoder,
)
from subnetbench.metagraph import display_network, summarise
from subnetbench.report import finite_json
from subnetbench.results import ErrorKind, Observation
from subnetbench.runner import SuiteResult, run_suite
from subnetbench.tasks import Expectation, score, score_consensus

from .test_chat_adapters import ENGY_CATALOG, TASK
from .test_metagraph import _Balance, _Metagraph, _Neuron

CHAIN = (
    'name = "t"\nkind = "jsonrpc"\n[[task]]\nid = "c"\nrequest = { method = "system_chain" }\n'
    'expect = { kind = "equals", value = "Bittensor" }\n'
)


def _suite(tmp_path: Path, *nodes: str, repeats: int = 1) -> SuiteConfig:
    tasks = tmp_path / "tasks.toml"
    tasks.write_text(CHAIN)
    targets = [TargetConfig(adapter="opentensor_public", options={"node": n}) for n in nodes]
    return SuiteConfig(name="s", tasks=tasks, repeats=repeats, targets=targets)


def _run(
    suite: SuiteConfig,
    handler: Any,
    *,
    recorder: Recorder | None = None,
    replayer: Replayer | None = None,
    max_bytes: int = 1 << 20,
) -> SuiteResult:
    settings = RunSettings(warmup=0, host_min_interval_s=0)

    async def go() -> SuiteResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            http = Http(
                client,
                HostPacer(0, enabled=False),
                recorder=recorder,
                replayer=replayer,
                timeout_s=5,
                max_response_bytes=max_bytes,
            )
            return await run_suite(suite, settings, http)

    return asyncio.run(go())


def _one(result: SuiteResult) -> Observation:
    assert len(result.observations) == 1
    return result.observations[0]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text='{"jsonrpc":"2.0","id":1,"result":NaN}'),
        httpx.Response(200, text="[" * 2000 + "]" * 2000),
        httpx.Response(302, json={"jsonrpc": "2.0", "id": 1, "result": "Bittensor"}),
        httpx.Response(200, content=b"x" * (2 << 20)),
    ],
    ids=["nan", "deep", "redirect", "too-large"],
)
def test_bad_responses_are_invalid_not_answers(tmp_path: Path, response: httpx.Response) -> None:
    obs = _one(_run(_suite(tmp_path, "lite"), lambda r: response))
    assert not obs.available
    assert obs.error_kind is ErrorKind.INVALID_RESPONSE


def test_gzip_bomb_is_cut_off_by_decoded_size(tmp_path: Path) -> None:
    bomb = gzip.compress(b"0" * (20 << 20))  # 20 MB decoded, ~20 KB on the wire

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=bomb, headers={"content-encoding": "gzip"})

    obs = _one(_run(_suite(tmp_path, "lite"), handler))
    assert obs.error_kind is ErrorKind.INVALID_RESPONSE
    assert "larger than" in (obs.error or "")


def test_too_large_replays_as_too_large(tmp_path: Path) -> None:
    suite = _suite(tmp_path, "lite")
    rec = tmp_path / "rec"
    _run(suite, lambda r: httpx.Response(200, content=b"x" * (2 << 20)), recorder=Recorder(rec))
    obs = _one(_run(suite, lambda r: httpx.Response(500), replayer=Replayer(rec)))
    assert obs.error_kind is ErrorKind.INVALID_RESPONSE


def test_echoed_api_key_is_redacted_everywhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = "sk-engy-SECRET123"
    monkeypatch.setenv("ENGY_API_KEY", key)
    rec = tmp_path / "rec"

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(200, json=ENGY_CATALOG)
        return httpx.Response(401, text=f"bad key: {req.headers['authorization']}")

    async def go() -> str:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            http = Http(client, HostPacer(0, enabled=False), recorder=Recorder(rec))
            adapter = build_adapter("sn53_engy", {"model": "m-1"}, http)
            await adapter.prepare("chat")
            try:
                await adapter.run("chat", TASK)
            except Exception as exc:  # AdapterError
                return str(exc)
            raise AssertionError("expected an HTTP 401 error")

    message = asyncio.run(go())
    assert key not in message
    assert "<redacted>" in message
    recording = (rec / "recording.jsonl").read_bytes()
    assert b"SECRET123" not in recording

    for line in recording.splitlines():
        entry = json.loads(line)
        assert b"SECRET123" not in base64.b64decode(entry.get("body_b64", ""))


def test_replay_past_the_recording_is_an_error_not_an_outage(tmp_path: Path) -> None:
    rec = tmp_path / "rec"
    _run(
        _suite(tmp_path, "lite", repeats=2),
        lambda r: httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "Bittensor"}),
        recorder=Recorder(rec),
    )
    with pytest.raises(ConfigError, match="does not match"):
        _run(
            _suite(tmp_path, "lite", repeats=3),
            lambda r: httpx.Response(500),
            replayer=Replayer(rec),
        )


def test_target_missing_from_recording_is_skipped(tmp_path: Path) -> None:
    rec = tmp_path / "rec"
    ok = httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "Bittensor"})
    _run(_suite(tmp_path, "lite"), lambda r: ok, recorder=Recorder(rec))
    res = _run(_suite(tmp_path, "lite", "archive"), lambda r: ok, replayer=Replayer(rec))
    status = {t.target_id: (t.status, t.skip_reason) for t in res.targets}
    assert status["opentensor-public.archive"][0] == "skipped"
    assert "not in the recording" in (status["opentensor-public.archive"][1] or "")
    assert {o.target_id for o in res.observations} == {"opentensor-public.lite"}


@pytest.mark.parametrize(
    "line",
    [
        "[1]",
        '{"key": "k", "method": "GET", "url": "u", "elapsed_s": -1, "status": 200, "body": ""}',
        '{"key": "k", "method": "GET", "url": "u", "elapsed_s": NaN, "status": 200, "body": ""}',
        '{"key": "k", "method": "GET", "url": "u", "elapsed_s": 1, "status": "200", "body": ""}',
        '{"key": "k", "method": "GET", "url": "u", "elapsed_s": 1, "status": 200, '
        '"body_b64": "@@"}',
        '{"method": "GET", "url": "u", "elapsed_s": 1, "status": 200, "body": ""}',
    ],
    ids=["not-object", "negative", "nan", "status-str", "bad-b64", "no-key"],
)
def test_corrupt_recordings_are_rejected(tmp_path: Path, line: str) -> None:
    (tmp_path / "recording.jsonl").write_text(line + "\n")
    with pytest.raises(ValueError):
        Replayer(tmp_path)


def test_booleans_are_not_numbers_when_scoring() -> None:
    equals = Expectation(kind="equals", value=1, field="x")
    assert score(equals, {"x": True}) == 0.0
    assert score(equals, {"x": 1.0}) == 1.0
    consensus = Expectation(kind="consensus", field="x")
    scores = score_consensus(consensus, {"a": {"x": 1}, "b": {"x": True}, "c": {"x": 2}})
    assert scores == {"a": None, "b": None, "c": None}


@pytest.mark.parametrize("value", [10**400, -1, "1e400", float("inf"), "nan", True, 1e300])
def test_prices_must_be_finite_sane_numbers(value: Any) -> None:
    assert as_float(value) is None


@pytest.mark.parametrize(
    "usage",
    [
        {"prompt_tokens": -5, "completion_tokens": 1},
        {"prompt_tokens": True, "completion_tokens": 1},
        {"prompt_tokens": 10**400, "completion_tokens": 1},
        {"prompt_tokens": 1.5, "completion_tokens": 1},
    ],
)
def test_implausible_usage_gives_unknown_cost(usage: dict[str, Any]) -> None:
    async def go() -> float | None:
        async with httpx.AsyncClient() as client:
            adapter = build_adapter("sn53_engy", {"model": "m-1"}, Http(client, HostPacer(0)))
            assert isinstance(adapter, OpenAIChatAdapter)
            adapter.summarise(ENGY_CATALOG)
            return adapter._cost(usage)

    assert asyncio.run(go()) is None


def test_partial_cost_gives_no_total() -> None:
    def obs(i: int, cost: float | None) -> Observation:
        return Observation("a", f"t{i}", 0, True, 0.1, None, 1.0, cost)

    summaries, _ = analyse(
        {"a": [obs(0, 1.0), obs(1, None), obs(2, 3.0)]},
        AnalysisSettings(bootstrap_resamples=100),
    )
    s = summaries["a"]
    assert s.cost_usd_total is None
    assert s.cost_usd_per_attempt == pytest.approx(2.0)
    assert s.cost_known_attempts == 2


def test_quality_counts_tasks_not_rounds() -> None:
    """One task failing in every round is a single discordant task, not 12."""

    def obs(target: str, task: int, repeat: int, ok: bool) -> Observation:
        return Observation(target, f"t{task}", repeat, True, 0.1, None, float(ok), 0.0)

    good = [obs("good", t, r, True) for t in range(8) for r in range(12)]
    bad = [obs("bad", t, r, t != 0) for t in range(8) for r in range(12)]
    _, verdicts = analyse({"good": good, "bad": bad}, AnalysisSettings(bootstrap_resamples=200))
    quality = verdicts[Metric.QUALITY]
    assert quality.comparisons[0].n_items == 8
    assert quality.comparisons[0].status == "not_significant"
    assert quality.ranking is None


def test_non_finite_chain_values_do_not_poison_the_summary() -> None:
    inf = float("inf")
    neurons = [
        _Neuron(False, True, inf, 0.0, _Balance(1), _Balance(0)),
        _Neuron(False, True, 0.5, 0.0, _Balance(1), _Balance(0)),
    ]
    s = summarise(_Metagraph(price=float("nan"), neurons=neurons))
    assert s.price_tao_per_alpha is None
    values = [v for v in vars(s).values() if isinstance(v, float)]
    assert all(math.isfinite(v) for v in values)


def test_report_json_is_always_strict() -> None:
    data = {"a": [1.0, float("nan"), {"b": float("inf")}], "c": "x"}
    assert finite_json(data) == {"a": [1.0, None, {"b": None}], "c": "x"}


def test_network_url_credentials_are_hidden() -> None:
    assert display_network("finney") == "finney"
    shown = display_network("wss://user:pw@rpc.example.io:443/ws?authorization=bm_SECRET#x")
    assert shown == "wss://rpc.example.io:443/..."
    assert display_network("ws://[::1]:9944") == "ws://[::1]:9944"
    assert display_network("ws://host:99999") == "<invalid network URL>"


def test_terminal_output_drops_control_characters() -> None:
    assert _plain("\x1b]0;pwned\x07\x1b[2JFAKE\nline\u202e") == "]0;pwned[2JFAKE\nline"


def test_render_reports_malformed_report(tmp_path: Path) -> None:
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"schema": "subnetbench.report/1"}))
    assert main(["render", str(path)]) == 2


def test_ctrl_c_writes_a_partial_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    import signal

    from subnetbench import cli

    calls = {"n": 0}

    async def handler(req: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0)  # a real request yields to the event loop
        calls["n"] += 1
        if calls["n"] == 5:
            os.kill(os.getpid(), signal.SIGINT)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "Bittensor"})

    def client(*, timeout_s: float, user_agent: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(cli, "build_client", client)
    suite = _suite(tmp_path, "lite", "archive", repeats=6)
    cfg = tmp_path / "c.toml"
    cfg.write_text(
        'output_dir = "out"\n[run]\nwarmup = 0\nhost_min_interval_s = 0\n'
        f'[[suite]]\nname = "s"\ntasks = "{suite.tasks.as_posix()}"\nrepeats = 6\n'
        'targets = [{ adapter = "opentensor_public", options = { node = "lite" } },'
        ' { adapter = "opentensor_public", options = { node = "archive" } }]\n'
        "[metagraph]\nenabled = false\n"
    )
    assert main(["run", "-c", str(cfg), "-q"]) == 130
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert any("Interrupted" in n for n in report["meta"]["notes"])
    attempts = sum(s["attempts"] for s in report["suites"][0]["summaries"].values())
    assert 0 < attempts < 12


def _decode(encoding: str, raw: bytes, limit: int, step: int = 65536) -> bytes:
    decoder = _BoundedDecoder(encoding, limit)
    for i in range(0, len(raw), step):
        decoder.feed(raw[i : i + step])
    return decoder.finish()


def test_decoder_caps_output_of_a_compression_bomb() -> None:
    bomb = gzip.compress(b"0" * (64 << 20))  # 64 MB decoded from ~64 KB
    with pytest.raises(ResponseTooLarge):
        _decode("gzip", bomb, 1 << 20)


@pytest.mark.parametrize("encoding", ["gzip, gzip", "br", "zstd"])
def test_decoder_rejects_stacked_or_unknown_encodings(encoding: str) -> None:
    with pytest.raises(ResponseRejected):
        _BoundedDecoder(encoding, 1 << 20)


@pytest.mark.parametrize(
    ("encoding", "raw"),
    [
        ("gzip", gzip.compress(b"hello")),
        ("deflate", zlib.compress(b"hello")),
        ("deflate", zlib.compress(b"hello")[2:-4]),  # raw deflate, as many servers send
        ("identity", b"hello"),
        ("", b"hello"),
    ],
)
@pytest.mark.parametrize("step", [1, 3, 4096])
def test_decoder_round_trips_any_chunking(encoding: str, raw: bytes, step: int) -> None:
    assert _decode(encoding, raw, 100, step) == b"hello"


def test_out_of_range_numbers_are_invalid_json(tmp_path: Path) -> None:
    body = '{"jsonrpc":"2.0","id":1,"result":1e400}'
    obs = _one(_run(_suite(tmp_path, "lite"), lambda r: httpx.Response(200, text=body)))
    assert obs.error_kind is ErrorKind.INVALID_RESPONSE


def test_objects_and_arrays_never_compare_equal() -> None:
    equals = Expectation(kind="equals", value={"a": 1}, field="x")
    assert score(equals, {"x": [["a", 1]]}) == 0.0
    assert score(equals, {"x": {"a": 1.0}}) == 1.0
    fake_bool = Expectation(kind="equals", value=True, field="x")
    assert score(fake_bool, {"x": ["bool", True]}) == 0.0


def test_replay_with_changed_tasks_is_an_error(tmp_path: Path) -> None:
    ok = httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "Bittensor"})
    rec = tmp_path / "rec"
    _run(_suite(tmp_path, "lite"), lambda r: ok, recorder=Recorder(rec))
    changed = _suite(tmp_path, "lite")
    changed.tasks.write_text(CHAIN.replace("system_chain", "system_name"))
    with pytest.raises(ConfigError, match="does not match"):
        _run(changed, lambda r: ok, replayer=Replayer(rec))


def test_invalid_network_url_is_a_config_error() -> None:
    from subnetbench.config import MetagraphConfig

    with pytest.raises(ValueError, match="network URL"):
        MetagraphConfig(network="ws://127.0.0.1:99999")


def test_escaped_forms_of_a_key_are_redacted() -> None:
    http = Http(httpx.AsyncClient(), HostPacer(0))
    key = 'ab/cd+ef=gh"ij'
    http.register_secret(key)
    for form in (key, 'ab/cd+ef=gh\\"ij', "ab%2Fcd%2Bef%3Dgh%22ij"):
        assert http.scrub(f"echo {form} end") == "echo <redacted> end"


def test_single_use_signatures_are_not_accumulated() -> None:
    http = Http(httpx.AsyncClient(), HostPacer(0))
    for i in range(100):
        http._register_headers({"X-Bittensor-Signature": f"sig-{i:08d}-xxxxxxxx"})
    http._register_headers({"Authorization": "Bearer sk-live-12345678"})
    assert "sk-live-12345678" in http._secrets
    assert not any(s.startswith("sig-") for s in http._secrets)


CHUTES_CATALOG = {"data": [{"id": "m-x", "price": {"input": {"usd": 1}, "output": {"usd": 2}}}]}


def test_identical_replay_keeps_skips_and_uses_every_exchange(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A target skipped when recorded must not consume another target's exchanges."""
    monkeypatch.delenv("CHUTES_API_KEY", raising=False)
    monkeypatch.delenv("SUBNETBENCH_WALLET_NAME", raising=False)
    root = Path(__file__).resolve().parent.parent
    chat = SuiteConfig(
        name="chat",
        tasks=root / "tasks" / "chat.toml",
        repeats=1,
        targets=[TargetConfig(adapter="sn64_chutes", options={"model": "m-x"})],
    )
    catalog = SuiteConfig(
        name="cat",
        tasks=root / "tasks" / "service_catalog.toml",
        repeats=3,
        targets=[TargetConfig(adapter="sn64_chutes")],
    )
    settings = RunSettings(warmup=1, host_min_interval_s=0)
    rec = tmp_path / "rec"

    async def go(**kw: Any) -> tuple[list[SuiteResult], Http]:
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=CHUTES_CATALOG)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            http = Http(client, HostPacer(0, enabled=False), **kw)
            return [await run_suite(s, settings, http) for s in (chat, catalog)], http

    recorded, _ = asyncio.run(go(recorder=Recorder(rec)))
    replayer = Replayer(rec)
    replayed, _ = asyncio.run(go(replayer=replayer))
    for a, b in zip(recorded, replayed, strict=True):
        assert [(t.status, t.skip_reason) for t in a.targets] == [
            (t.status, t.skip_reason) for t in b.targets
        ]
        assert [o.to_dict() for o in a.observations] == [o.to_dict() for o in b.observations]
    assert replayed[0].targets[0].status == "skipped"
    assert replayer.remaining == 0


def test_replay_is_independent_of_target_order(tmp_path: Path) -> None:
    ok = httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "Bittensor"})
    rec = tmp_path / "rec"
    recorded = _run(
        _suite(tmp_path, "lite", "archive", repeats=2), lambda r: ok, recorder=Recorder(rec)
    )
    replayer = Replayer(rec)
    replayed = _run(_suite(tmp_path, "archive", "lite", repeats=2), lambda r: ok, replayer=replayer)

    def rows(res: SuiteResult) -> list[tuple[str, str, int, float | None]]:
        return sorted((o.target_id, o.task_id, o.repeat, o.latency_s) for o in res.observations)

    assert rows(recorded) == rows(replayed)
    assert replayer.remaining == 0


def test_saygm_uses_published_retail_not_the_cheapest_route() -> None:
    payload = {
        "data": [
            {
                "id": "m",
                "pricing": {
                    "dimensions": {"input_per_mtok_ndollars": 1e8, "output_per_mtok_ndollars": 2e8}
                },
                "price_range": {
                    "ceiling": {
                        "basis": "published_retail",
                        "dimensions": {
                            "input_per_mtok_ndollars": 3e8,
                            "output_per_mtok_ndollars": 6e8,
                        },
                    }
                },
            },
            {
                "id": "old",
                "pricing": {
                    "dimensions": {"input_per_mtok_ndollars": 1e9, "output_per_mtok_ndollars": 1e9}
                },
            },
        ]
    }
    adapter = build_adapter("sn28_saygm", {}, Http(httpx.AsyncClient(), HostPacer(0)))
    assert isinstance(adapter, OpenAIChatAdapter)
    prices = adapter.parse_prices(payload)
    assert prices["m"] == pytest.approx((0.3, 0.6))
    assert prices["old"] == pytest.approx((1.0, 1.0))


def test_paid_warmup_cost_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENGY_API_KEY", "sk-engy-test-key")
    tasks = tmp_path / "chat.toml"
    tasks.write_text(
        'name = "c"\nkind = "chat"\n[[task]]\nid = "a"\n'
        'request = { prompt = "2+2?" }\nexpect = { kind = "number", value = 4 }\n'
    )
    suite = SuiteConfig(
        name="chat", tasks=tasks, repeats=1,
        targets=[TargetConfig(adapter="sn53_engy", options={"model": "m-1"})],
    )  # fmt: skip

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(200, json=ENGY_CATALOG)
        usage = {"prompt_tokens": 1000, "completion_tokens": 500}
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "4"}}], "usage": usage}
        )

    async def go() -> SuiteResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            http = Http(client, HostPacer(0, enabled=False))
            return await run_suite(suite, RunSettings(warmup=1, host_min_interval_s=0), http)

    res = asyncio.run(go())
    assert res.targets[0].extra["warmup_cost_usd"] == pytest.approx(0.002)
    assert [o.cost_usd for o in res.observations] == [pytest.approx(0.002)]


class _StreamingTransport(httpx.AsyncBaseTransport):
    """Serves a body in chunks without reading it first, like a real network."""

    def __init__(self, body: bytes, encoding: str):
        self.body, self.encoding = body, encoding

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        body = self.body

        async def chunks() -> Any:
            for i in range(0, len(body), 4096):
                yield body[i : i + 4096]

        headers = {"content-encoding": self.encoding, "content-type": "application/json"}
        return httpx.Response(200, headers=headers, stream=_Chunks(chunks()))


class _Chunks(httpx.AsyncByteStream):
    def __init__(self, it: Any):
        self._it = it

    async def __aiter__(self) -> Any:
        async for chunk in self._it:
            yield chunk


def _stream_fetch(body: bytes, encoding: str) -> Observation:
    async def go() -> Observation:
        async with httpx.AsyncClient(transport=_StreamingTransport(body, encoding)) as client:
            http = Http(client, HostPacer(0, enabled=False), max_response_bytes=1 << 20)
            adapter = build_adapter("opentensor_public", {"node": "lite"}, http)
            task_set_path = Path(__file__).resolve().parent.parent / "tasks" / "bittensor_rpc.toml"
            from subnetbench.runner import _attempt
            from subnetbench.tasks import load_taskset

            task = load_taskset(task_set_path).tasks[0]
            return await _attempt(adapter, "jsonrpc", task, 0, 10.0)

    return asyncio.run(go())


def test_streamed_gzip_is_decoded_by_the_bounded_decoder() -> None:
    body = gzip.compress(b'{"jsonrpc":"2.0","id":1,"result":"Bittensor"}')
    obs = _stream_fetch(body, "gzip")
    assert obs.available and obs.value == "Bittensor"


def test_streamed_gzip_bomb_is_stopped_at_the_cap() -> None:
    obs = _stream_fetch(gzip.compress(b"0" * (64 << 20)), "gzip")
    assert obs.error_kind is ErrorKind.INVALID_RESPONSE
    assert "larger than" in (obs.error or "")


def test_duplicate_builtin_adapter_names_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    from subnetbench import adapters

    monkeypatch.setattr(adapters, "_BUILTIN", (*adapters._BUILTIN, adapters._BUILTIN[0]))
    with pytest.raises(ConfigError, match="registered twice"):
        adapters.registry()


def _chat_suite(tmp_path: Path, adapter: str, model: str) -> SuiteConfig:
    tasks = tmp_path / "chat.toml"
    tasks.write_text(
        'name = "c"\nkind = "chat"\n[[task]]\nid = "a"\n'
        'request = { prompt = "2+2?" }\nexpect = { kind = "number", value = 4 }\n'
    )
    targets = [TargetConfig(adapter=adapter, options={"model": model})]
    return SuiteConfig(name="chat", tasks=tasks, repeats=2, targets=targets)


def _run_chat(suite: SuiteConfig, handler: Any, **kw: Any) -> SuiteResult:
    async def go() -> SuiteResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            http = Http(client, HostPacer(0, enabled=False), **kw)
            return await run_suite(suite, RunSettings(warmup=0, host_min_interval_s=0), http)

    return asyncio.run(go())


def _engy(req: httpx.Request) -> httpx.Response:
    if req.method == "GET":
        return httpx.Response(200, json=ENGY_CATALOG)
    body = {
        "choices": [{"message": {"content": "4"}}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
    }
    return httpx.Response(200, json=body)


def test_skip_after_preparation_requests_replays_exactly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENGY_API_KEY", "sk-engy-test-key")
    suite = _chat_suite(tmp_path, "sn53_engy", "not-in-catalog")
    rec = tmp_path / "rec"
    recorded = _run_chat(suite, _engy, recorder=Recorder(rec))
    monkeypatch.delenv("ENGY_API_KEY")
    replayer = Replayer(rec)
    replayed = _run_chat(suite, _engy, replayer=replayer)
    assert recorded.targets[0].status == replayed.targets[0].status == "skipped"
    assert recorded.targets[0].skip_reason == replayed.targets[0].skip_reason
    assert recorded.targets[0].extra == replayed.targets[0].extra  # prices come back
    assert replayer.remaining == 0


def test_target_dropped_when_recorded_is_dropped_on_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A client-side failure (a wallet that cannot sign) does not recur in replay."""
    from subnetbench.adapters import _openai

    monkeypatch.setenv("ENGY_API_KEY", "sk-engy-test-key")
    suite = _chat_suite(tmp_path, "sn53_engy", "m-1")
    rec = tmp_path / "rec"
    original = _openai.OpenAIChatAdapter._headers
    calls = {"n": 0}

    def flaky(self: Any, body: bytes) -> dict[str, str]:
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("keyfile is locked")
        return original(self, body)

    monkeypatch.setattr(_openai.OpenAIChatAdapter, "_headers", flaky)
    recorded = _run_chat(suite, _engy, recorder=Recorder(rec))
    monkeypatch.setattr(_openai.OpenAIChatAdapter, "_headers", original)
    replayer = Replayer(rec)
    replayed = _run_chat(suite, _engy, replayer=replayer)
    for res in (recorded, replayed):
        assert res.targets[0].status == "skipped"
        assert "keyfile is locked" in (res.targets[0].skip_reason or "")
        assert res.observations == []
    assert replayer.remaining == 0


def test_suite_subset_replay_counts_only_selected_suites(tmp_path: Path) -> None:
    rec = tmp_path / "recording.jsonl"
    entry = {"method": "GET", "url": "u", "elapsed_s": 0.1, "status": 200, "body_b64": ""}
    lines = [
        {**entry, "scope": "a/t", "key": "GET u -"},
        {**entry, "scope": "b/t", "key": "GET u -"},
        {**entry, "scope": "b/t", "key": "GET u -"},
    ]
    rec.write_text("".join(json.dumps(x) + "\n" for x in lines))
    replayer = Replayer(rec)
    assert replayer.remaining == 3
    assert replayer.remaining_in({"a"}) == 1
    assert replayer.remaining_in({"b"}) == 2


@pytest.mark.parametrize(
    ("confidence", "label"), [(0.95, "95% CI"), (0.975, "97.5% CI"), (0.999, "99.9% CI")]
)
def test_interval_labels_keep_fractional_confidence(confidence: float, label: str) -> None:
    from subnetbench.report.html import _ci_label

    assert _ci_label({"analysis": {"confidence": confidence}}) == label
