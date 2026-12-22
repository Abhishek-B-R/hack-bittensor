"""Runner and HTTP layer behaviour, with synthetic services (no network)."""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from subnetbench.config import RunSettings, SuiteConfig, TargetConfig
from subnetbench.http import HostPacer, Http, Recorder, Replayer
from subnetbench.results import ErrorKind
from subnetbench.runner import SuiteResult, run_suite

ROOT = Path(__file__).resolve().parent.parent
Handler = Callable[[httpx.Request], httpx.Response]


def _taskset(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "tasks.toml"
    path.write_text('name = "t"\nkind = "jsonrpc"\n' + body)
    return path


def _suite(tasks: Path, *nodes: str, repeats: int = 1) -> SuiteConfig:
    return SuiteConfig(
        name="s",
        tasks=tasks,
        repeats=repeats,
        targets=[TargetConfig(adapter="opentensor_public", options={"node": n}) for n in nodes],
    )


def _run(
    suite: SuiteConfig,
    handler: Handler,
    *,
    settings: RunSettings | None = None,
    recorder: Recorder | None = None,
    replayer: Replayer | None = None,
    pacer: HostPacer | None = None,
) -> SuiteResult:
    settings = settings or RunSettings(warmup=0, host_min_interval_s=0)

    async def go() -> SuiteResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            http = Http(
                client,
                pacer or HostPacer(0, enabled=False),
                recorder=recorder,
                replayer=replayer,
                timeout_s=settings.timeout_s,
            )
            return await run_suite(suite, settings, http)

    return asyncio.run(go())


def _rpc(result: object) -> httpx.Response:
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})


CONSENSUS = (
    '[[task]]\nid = "v"\nrequest = { method = "state_getRuntimeVersion" }\n'
    'expect = { kind = "consensus", field = "specVersion" }\n'
)


def test_targets_missing_the_field_cannot_win_consensus(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return _rpc({"specVersion": 300} if "entrypoint" in str(req.url) else {})

    res = _run(_suite(_taskset(tmp_path, CONSENSUS), "entrypoint", "lite", "archive"), handler)
    by_target = {o.target_id.split(".")[1]: o for o in res.observations}
    assert by_target["lite"].error_kind is ErrorKind.MISSING_FIELD
    assert by_target["lite"].available and by_target["lite"].score == 0.0
    # One answer out of three is not a majority of at least two: not scorable.
    assert by_target["entrypoint"].score is None


def test_consensus_majority_scores(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return _rpc({"specVersion": 300 if "archive" not in str(req.url) else 299})

    res = _run(_suite(_taskset(tmp_path, CONSENSUS), "entrypoint", "lite", "archive"), handler)
    scores = {o.target_id.split(".")[1]: o.score for o in res.observations}
    assert scores == {"entrypoint": 1.0, "lite": 1.0, "archive": 0.0}


CHAIN = (
    '[[task]]\nid = "c"\nrequest = { method = "system_chain" }\n'
    'expect = { kind = "equals", value = "Bittensor" }\n'
)


def test_null_error_with_result_is_success(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "result": "Bittensor", "error": None}
        )

    res = _run(_suite(_taskset(tmp_path, CHAIN), "lite"), handler)
    assert res.observations[0].score == 1.0
    assert res.observations[0].error_kind is None


def test_deeply_nested_json_is_invalid_not_fatal(tmp_path: Path) -> None:
    deep = "[" * 100_000 + "]" * 100_000
    res = _run(_suite(_taskset(tmp_path, CHAIN), "lite"), lambda r: httpx.Response(200, text=deep))
    assert res.observations[0].error_kind is ErrorKind.INVALID_RESPONSE


def test_pacing_wait_does_not_count_as_timeout(tmp_path: Path) -> None:
    tasks = _taskset(tmp_path, CHAIN + CHAIN.replace('id = "c"', 'id = "d"'))
    settings = RunSettings(warmup=0, timeout_s=0.5, host_min_interval_s=1.5)
    res = _run(
        _suite(tasks, "lite"),
        lambda r: _rpc("Bittensor"),
        settings=settings,
        pacer=HostPacer(1.5),
    )
    assert [o.available for o in res.observations] == [True, True]


def test_client_side_errors_drop_the_target_not_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from subnetbench.adapters import opentensor_public

    original = opentensor_public.OpentensorPublic.run

    async def flaky(self, kind, task):  # type: ignore[no-untyped-def]
        if self.node == "lite":
            raise KeyError("adapter bug")
        return await original(self, kind, task)

    monkeypatch.setattr(opentensor_public.OpentensorPublic, "run", flaky)
    res = _run(_suite(_taskset(tmp_path, CHAIN), "lite", "entrypoint"), lambda r: _rpc("Bittensor"))
    status = {t.target_id: (t.status, t.skip_reason) for t in res.targets}
    assert status["opentensor-public.lite"][0] == "skipped"
    assert "client-side error" in (status["opentensor-public.lite"][1] or "")
    assert {o.target_id for o in res.observations} == {"opentensor-public.entrypoint"}


def test_replay_reproduces_failures_in_place(tmp_path: Path) -> None:
    calls = {"n": 0}

    def live(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ReadTimeout("slow")
        if calls["n"] == 2:
            raise httpx.ConnectError("down")
        return _rpc("Bittensor")

    suite = _suite(_taskset(tmp_path, CHAIN), "lite", repeats=3)
    rec_dir = tmp_path / "rec"
    first = _run(suite, live, recorder=Recorder(rec_dir))
    second = _run(suite, lambda r: _rpc("never"), replayer=Replayer(rec_dir))
    outcome = [(o.repeat, o.available, o.error_kind) for o in first.observations]
    assert outcome == [
        (0, False, ErrorKind.TIMEOUT),
        (1, False, ErrorKind.TRANSPORT),
        (2, True, None),
    ]
    assert [(o.repeat, o.available, o.error_kind) for o in second.observations] == outcome


def test_recording_replaces_older_recording(tmp_path: Path) -> None:
    suite = _suite(_taskset(tmp_path, CHAIN), "lite")
    rec_dir = tmp_path / "rec"
    _run(suite, lambda r: _rpc("Old"), recorder=Recorder(rec_dir))
    _run(suite, lambda r: _rpc("Bittensor"), recorder=Recorder(rec_dir))
    replayed = _run(suite, lambda r: _rpc("never"), replayer=Replayer(rec_dir))
    assert replayed.observations[0].value == "Bittensor"


def test_replay_is_byte_exact(tmp_path: Path) -> None:
    raw = b'{"jsonrpc":"2.0","id":1,"result":"Bittensor\xff"}'
    suite = _suite(_taskset(tmp_path, CHAIN), "lite")
    rec_dir = tmp_path / "rec"
    live = _run(suite, lambda r: httpx.Response(200, content=raw), recorder=Recorder(rec_dir))
    entry = json.loads((rec_dir / "recording.jsonl").read_text().splitlines()[0])
    assert base64.b64decode(entry["body_b64"]) == raw
    replayed = _run(suite, lambda r: _rpc("never"), replayer=Replayer(rec_dir))
    assert live.observations[0].error_kind is ErrorKind.INVALID_RESPONSE
    assert replayed.observations[0].error_kind is ErrorKind.INVALID_RESPONSE
