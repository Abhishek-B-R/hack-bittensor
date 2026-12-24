"""CLI behaviour, offline: replays the recorded SN19 fixture."""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest

from subnetbench.cli import main
from subnetbench.config import load_dotenv
from subnetbench.metagraph import fetch_summaries
from subnetbench.report import render_html

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "sn19"
TASKS = ROOT / "tasks" / "bittensor_rpc.toml"


def _config(tmp_path: Path, extra_suite: str = "", run: str = "repeats = 2") -> Path:
    path = tmp_path / "c.toml"
    path.write_text(
        f'output_dir = "out"\n[run]\n{run}\nwarmup = 1\nseed = 7\nmin_pairs = 4\n'
        f'[[suite]]\nname = "bittensor-rpc"\ntasks = "{TASKS.as_posix()}"\n'
        'targets = [{ adapter = "sn19_blockmachine", options = { region = "dynamic" } },'
        ' { adapter = "opentensor_public", options = { node = "entrypoint" } }]\n'
        f"{extra_suite}[metagraph]\nenabled = false\n[registry]\nenabled = false\n"
    )
    return path


def _replay(cfg: Path, out: Path, *extra: str) -> int:
    return main(["run", "-c", str(cfg), "--replay", str(FIXTURE), "-o", str(out), "-q", *extra])


def test_replay_run_writes_labelled_reports(tmp_path: Path) -> None:
    assert _replay(_config(tmp_path), tmp_path / "out") == 0
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert report["meta"]["data_source"].startswith("replay of ")
    assert "FIXTURE REPLAY" in (tmp_path / "out" / "report.html").read_text()


def test_bad_late_suite_fails_before_any_traffic(tmp_path: Path) -> None:
    bad = (
        '[[suite]]\nname = "second"\n'
        f'tasks = "{TASKS.as_posix()}"\n'
        'targets = [{ adapter = "sn19_blockmachine", options = { regoin = "eu" } }]\n'
    )
    assert _replay(_config(tmp_path, bad), tmp_path / "out") == 2
    assert not (tmp_path / "out").exists()


def test_repeats_flag_overrides_suite_repeats(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    text = cfg.read_text().replace('name = "bittensor-rpc"', 'name = "bittensor-rpc"\nrepeats = 2')
    cfg.write_text(text)
    assert _replay(cfg, tmp_path / "out", "--repeats", "1") == 0
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert report["suites"][0]["repeats"] == 1
    assert report["meta"]["config"]["run"]["repeats"] == 1


@pytest.mark.parametrize("value", ["0", "-3", "1001", "x"])
def test_repeats_flag_is_validated(tmp_path: Path, value: str) -> None:
    with pytest.raises(SystemExit) as exc:
        _replay(_config(tmp_path), tmp_path / "out", f"--repeats={value}")
    assert exc.value.code == 2


def test_run_where_every_attempt_failed_exits_nonzero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from subnetbench import cli

    def client(*, timeout_s: float, user_agent: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503)))

    monkeypatch.setattr(cli, "build_client", client)
    cfg = _config(tmp_path, run="repeats = 2\nhost_min_interval_s = 0")
    out = tmp_path / "out"
    assert main(["run", "-c", str(cfg), "-o", str(out), "-q"]) == 1
    report = json.loads((out / "report.json").read_text())
    observations = report["suites"][0]["observations"]
    assert observations and not any(o["available"] for o in observations)


def test_run_with_targets_missing_from_recording_skips_them(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    cfg.write_text(cfg.read_text().replace('"dynamic"', '"eu"').replace('"entrypoint"', '"lite"'))
    assert _replay(cfg, tmp_path / "out") == 1
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert {t["status"] for t in report["suites"][0]["targets"]} == {"skipped"}


def test_report_paths_never_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert _replay(_config(tmp_path), tmp_path / "out") == 0
    text = (tmp_path / "out" / "report.json").read_text()
    assert str(ROOT) not in text
    assert str(tmp_path) not in text


def test_render_escapes_crafted_reports(tmp_path: Path) -> None:
    src = json.loads((ROOT / "reports" / "sample" / "report.json").read_text(encoding="utf-8"))
    evil = "<img src=x onerror=alert(1)>"
    src["suites"][0]["repeats"] = evil
    src["meta"]["analysis"]["alpha"] = evil
    src["meta"]["analysis"]["confidence"] = evil
    html = render_html(src)
    assert evil not in html
    assert "&lt;img src=x" in html


@pytest.mark.parametrize("content", ["not json", "[1, 2]"])
def test_render_rejects_bad_input(tmp_path: Path, content: str) -> None:
    path = tmp_path / "r.json"
    path.write_text(content)
    assert main(["render", str(path)]) == 2
    assert main(["render", str(tmp_path / "missing.json")]) == 2


def test_unknown_network_is_a_reported_failure_not_a_crash() -> None:
    summaries, failures = fetch_summaries([19, 64], network="bogus")
    assert summaries == []
    assert [f.netuid for f in failures] == [19, 64]


def test_dotenv_comments_and_empty_exports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("SBX_A", "SBX_B", "SBX_C"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("SBX_D", "")
    env = tmp_path / ".env"
    env.write_text('SBX_A=abc # comment\nSBX_B="q v" # c\nSBX_C=has#hash\nSBX_D=filled\n')
    load_dotenv(env)
    assert [os.environ[k] for k in ("SBX_A", "SBX_B", "SBX_C", "SBX_D")] == [
        "abc",
        "q v",
        "has#hash",
        "filled",
    ]


def test_closed_output_pipe_ends_quietly() -> None:
    """``subnetbench adapters | head -1`` must not print a traceback."""
    import subprocess
    import sys

    code = "import sys; from subnetbench.cli import main; sys.exit(main(['adapters']))"
    # -u: unbuffered, so the failed write happens inside main(), as with a
    # terminal pipe that closes mid-output.
    proc = subprocess.Popen(
        [sys.executable, "-u", "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    assert proc.stdout is not None and proc.stderr is not None
    proc.stdout.close()  # the reader goes away before the first line
    err = proc.stderr.read().decode()
    proc.wait(timeout=60)
    assert "Traceback" not in err and "BrokenPipe" not in err, err
    assert proc.returncode == 141
