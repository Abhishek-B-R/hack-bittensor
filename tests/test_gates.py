"""Pass/fail gates (``subnetbench check`` and ``run --min-availability`` /
``--fail-on-unpublished``), bundled default configs, and third-party adapters
loaded through the ``subnetbench.adapters`` entry point group."""

from __future__ import annotations

import json
import tomllib
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import Any, ClassVar

import pytest

from subnetbench import adapters as adapters_pkg
from subnetbench import cli
from subnetbench.adapters import Adapter, AdapterOutput, build_adapter, registry
from subnetbench.config import ConfigError
from subnetbench.gates import GATE_FAILED_EXIT, Gates, evaluate
from subnetbench.tasks import SuiteKind, Task

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
FIXTURE = ROOT / "tests" / "fixtures" / "sn19"
TASKS = ROOT / "tasks" / "bittensor_rpc.toml"


def _report(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((REPORTS / name / "report.json").read_text())
    return data


# --- gates on the committed, real reports ---------------------------------


def test_unpublished_gate_fails_on_the_two_sn19_gateways_missing_from_chain() -> None:
    result = evaluate(_report("sample-2026-12-24"), Gates(fail_on_unpublished=True))
    assert not result.passed
    assert len(result.failures) == 2
    assert all("not published on chain by SN19" in f for f in result.failures)
    assert any("rpc-bittensor-eu.blockmachine.io" in f for f in result.failures)
    assert any("rpc-bittensor-us-east.blockmachine.io" in f for f in result.failures)


def test_unpublished_gate_needs_a_registry_section() -> None:
    result = evaluate(_report("sample"), Gates(fail_on_unpublished=True))
    assert result.failures == (
        "registry gate: the report has no registry section "
        "(run without --no-registry, and not from a replay)",
    )


def test_availability_gate_names_the_target_below_threshold() -> None:
    india = _report("sample-india")
    assert evaluate(india, Gates(min_availability=0.98)).passed
    result = evaluate(india, Gates(min_availability=0.99))
    assert len(result.failures) == 1
    assert "98.96% (95 of 96) below 99.00%" in result.failures[0]
    assert "lite" in result.failures[0]


def test_availability_gate_fails_when_nothing_was_measured() -> None:
    report = {"suites": [{"name": "s", "targets": [], "summaries": {}}]}
    result = evaluate(report, Gates(min_availability=0.5))
    assert result.failures == ("availability gate: no target was measured",)


def test_unknown_registry_status_is_a_note_not_a_failure() -> None:
    report = {
        "suites": [],
        "registry": {
            "checks": [
                {
                    "status": "unknown",
                    "netuid": 64,
                    "method": "GET",
                    "url": "https://x.example/m",
                    "target_id": "sn64-chutes",
                }
            ]
        },
    }
    result = evaluate(report, Gates(fail_on_unpublished=True))
    assert result.passed
    assert result.notes == ("registry unreadable for SN64: GET https://x.example/m (sn64-chutes)",)


def test_inactive_gates_pass_anything() -> None:
    assert not Gates().active
    assert evaluate({}, Gates()).passed


# --- the check command ----------------------------------------------------


def test_check_command_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    dec24 = str(REPORTS / "sample-2026-12-24" / "report.json")
    assert cli.main(["check", dec24, "--fail-on-unpublished"]) == GATE_FAILED_EXIT
    out = capsys.readouterr().out
    assert out.count("gate failed:") == 2
    assert cli.main(["check", dec24, "--min-availability", "0.95"]) == 0
    assert "gates: passed" in capsys.readouterr().out


def test_latency_gate_names_slow_targets_on_the_india_run() -> None:
    india = _report("sample-india")
    assert evaluate(india, Gates(max_median_latency_ms=1100)).passed
    result = evaluate(india, Gates(max_median_latency_ms=950))
    # Medians on that run: SN19 dynamic 975 ms and US East 1001 ms; all else below.
    assert len(result.failures) == 2
    assert any(f.startswith("median latency 975 ms above 950 ms: SN19") for f in result.failures)
    assert any(f.startswith("median latency 1001 ms above 950 ms") for f in result.failures)


def test_latency_gate_skips_targets_that_never_answered() -> None:
    dec30 = _report("sample-2026-12-30")
    # SN91 answered 0 of 12 there, so it has no latency; the other medians are
    # 14 to 201 ms. The gate passes; only the availability gate catches SN91.
    assert evaluate(dec30, Gates(max_median_latency_ms=250)).passed
    both = evaluate(dec30, Gates(min_availability=0.95, max_median_latency_ms=250))
    assert len(both.failures) == 1 and "SN91" in both.failures[0]


def test_latency_gate_with_no_latency_data_fails() -> None:
    empty = {"suites": [{"name": "s", "targets": [], "summaries": {}}]}
    result = evaluate(empty, Gates(max_median_latency_ms=100))
    assert result.failures == ("latency gate: no target has latency data",)


@pytest.mark.parametrize("value", ["0", "-5", "nan", "inf", "x", "600001"])
def test_latency_gate_flag_is_validated(value: str) -> None:
    report = str(REPORTS / "sample" / "report.json")
    with pytest.raises(SystemExit) as exc:
        cli.main(["check", report, "--max-median-latency-ms", value])
    assert exc.value.code == 2


def test_check_command_latency_gate_exit_code(capsys: pytest.CaptureFixture[str]) -> None:
    india = str(REPORTS / "sample-india" / "report.json")
    assert cli.main(["check", india, "--max-median-latency-ms", "950"]) == GATE_FAILED_EXIT
    assert capsys.readouterr().out.count("gate failed: median latency") == 2


def test_check_command_needs_a_gate(capsys: pytest.CaptureFixture[str]) -> None:
    report = str(REPORTS / "sample" / "report.json")
    assert cli.main(["check", report]) == 2
    assert "nothing to check" in capsys.readouterr().err


def test_check_command_rejects_non_reports(tmp_path: Path) -> None:
    bad = tmp_path / "x.json"
    bad.write_text('{"schema": "other"}')
    assert cli.main(["check", str(bad), "--min-availability", "0.5"]) == 2


@pytest.mark.parametrize("value", ["-0.1", "1.5", "abc", "95"])
def test_min_availability_is_a_fraction(value: str) -> None:
    report = str(REPORTS / "sample" / "report.json")
    with pytest.raises(SystemExit) as exc:
        cli.main(["check", report, f"--min-availability={value}"])
    assert exc.value.code == 2


def _replay_config(tmp_path: Path) -> Path:
    path = tmp_path / "c.toml"
    path.write_text(
        'output_dir = "out"\n[run]\nrepeats = 2\nwarmup = 1\nseed = 7\nmin_pairs = 4\n'
        f'[[suite]]\nname = "bittensor-rpc"\ntasks = "{TASKS.as_posix()}"\n'
        'targets = [{ adapter = "sn19_blockmachine", options = { region = "dynamic" } },'
        ' { adapter = "opentensor_public", options = { node = "entrypoint" } }]\n'
        "[metagraph]\nenabled = false\n[registry]\nenabled = false\n"
    )
    return path


def test_run_applies_gates_after_writing_the_report(tmp_path: Path) -> None:
    cfg = str(_replay_config(tmp_path))
    out = tmp_path / "out"
    base = ["run", "-c", cfg, "--replay", str(FIXTURE), "-o", str(out), "-q"]
    assert cli.main([*base, "--min-availability", "0.9"]) == 0
    # A replay has no registry section, so the registry gate cannot pass,
    # and the report is still written for inspection.
    assert cli.main([*base, "--fail-on-unpublished"]) == GATE_FAILED_EXIT
    assert (out / "report.json").is_file()


# --- bundled default configs -----------------------------------------------


def test_wheel_bundles_the_default_configs_and_tasks() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    include = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    assert include == {
        "configs": "subnetbench/_bundled/configs",
        "tasks": "subnetbench/_bundled/tasks",
    }
    # Bundled configs must keep finding their task sets: every relative tasks
    # path stays inside the copied tree.
    for config in (ROOT / "configs").glob("*.toml"):
        for suite in tomllib.loads(config.read_text()).get("suite", []):
            assert suite["tasks"].startswith("../tasks/"), config.name
            assert (ROOT / "configs" / suite["tasks"]).resolve().is_file()


def _fake_bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bundle = tmp_path / "site" / "_bundled"
    (bundle / "configs").mkdir(parents=True)
    (bundle / "tasks").mkdir()
    (bundle / "tasks" / "bittensor_rpc.toml").write_text(TASKS.read_text())
    cfg = _replay_config(tmp_path).read_text()
    cfg = cfg.replace('output_dir = "out"', 'output_dir = "../reports/latest"')
    cfg = cfg.replace(TASKS.as_posix(), "../tasks/bittensor_rpc.toml")
    (bundle / "configs" / "bench.toml").write_text(cfg)
    monkeypatch.setattr(cli, "BUNDLED_ROOT", bundle)
    monkeypatch.setattr(cli, "_SOURCE_ROOT", tmp_path / "no-checkout")
    return bundle


def test_resolve_config_prefers_a_local_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = _fake_bundle(tmp_path, monkeypatch)
    work = tmp_path / "work"
    (work / "configs").mkdir(parents=True)
    monkeypatch.chdir(work)
    assert cli._resolve_config(Path("configs/bench.toml")) == (
        bundle / "configs" / "bench.toml",
        True,
    )
    (work / "configs" / "bench.toml").write_text("")
    assert cli._resolve_config(Path("configs/bench.toml")) == (Path("configs/bench.toml"), False)
    # Only the documented configs/<name> shape falls back.
    assert cli._resolve_config(Path("bench.toml")) == (Path("bench.toml"), False)
    assert cli._resolve_config(Path("configs/nope.toml")) == (Path("configs/nope.toml"), False)


def test_run_outside_a_checkout_uses_the_bundle_and_writes_to_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bundle = _fake_bundle(tmp_path, monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    assert cli.main(["run", "--replay", str(FIXTURE)]) == 0
    assert "using the bundled configs/bench.toml" in capsys.readouterr().err
    report = json.loads((work / "reports" / "latest" / "report.json").read_text())
    assert not (bundle / "reports").exists()
    assert report["meta"]["config"]["suites"][0]["tasks"] == "<bundled>/tasks/bittensor_rpc.toml"
    assert str(tmp_path) not in json.dumps(report)


def test_missing_config_still_explains_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "BUNDLED_ROOT", tmp_path / "none")
    monkeypatch.setattr(cli, "_SOURCE_ROOT", tmp_path / "none")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["run"]) == 2
    assert "config file not found" in capsys.readouterr().err


# --- third-party adapters through entry points --------------------------------


class _Echo(Adapter):
    """SN999 test adapter from another package."""

    name: ClassVar[str] = "sn999_echo"
    netuid: ClassVar[int | None] = 999
    service: ClassVar[str] = "Echo"
    kinds: ClassVar[frozenset[SuiteKind]] = frozenset({"jsonrpc"})

    def endpoints(self, kind: SuiteKind) -> tuple[tuple[str, str], ...]:
        return (("POST", "https://echo.example"),)

    async def run(self, kind: SuiteKind, task: Task) -> AdapterOutput:
        raise NotImplementedError


class _NotAnAdapter:
    name = "sn998_bad"


def _with_entry_points(monkeypatch: pytest.MonkeyPatch, *eps: EntryPoint) -> None:
    def fake(*, group: str) -> tuple[EntryPoint, ...]:
        assert group == "subnetbench.adapters"
        return eps

    monkeypatch.setattr(adapters_pkg, "entry_points", fake)


def _ep(name: str, attr: str) -> EntryPoint:
    return EntryPoint(name=name, value=f"{__name__}:{attr}", group="subnetbench.adapters")


def test_entry_point_adapter_is_registered_and_buildable(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_entry_points(monkeypatch, _ep("sn999_echo", "_Echo"))
    found = registry()
    assert found["sn999_echo"] is _Echo
    assert "sn19_blockmachine" in found
    adapter = build_adapter("sn999_echo", {}, http=None)  # type: ignore[arg-type]
    assert adapter.target_id == "sn999-echo"


def test_entry_point_must_be_an_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_entry_points(monkeypatch, _ep("sn998_bad", "_NotAnAdapter"))
    with pytest.raises(ConfigError, match="not an Adapter subclass"):
        registry()


def test_entry_point_cannot_shadow_a_builtin(monkeypatch: pytest.MonkeyPatch) -> None:
    class Shadow(_Echo):
        name: ClassVar[str] = "sn19_blockmachine"

    globals()["_Shadow"] = Shadow
    try:
        _with_entry_points(monkeypatch, _ep("shadow", "_Shadow"))
        with pytest.raises(ConfigError, match="registered twice"):
            registry()
    finally:
        del globals()["_Shadow"]


def test_availability_gate_catches_the_sn91_outage_of_2026_12_30() -> None:
    result = evaluate(_report("sample-2026-12-30"), Gates(min_availability=0.95))
    assert result.failures == (
        "availability 0.00% (0 of 12) below 95.00%: SN91 Ephemeris (service-catalog)",
    )
