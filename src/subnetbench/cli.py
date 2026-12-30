"""Command line interface: ``subnetbench run | check | metagraph | services | adapters |
render``."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import os
import sys
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .adapters import registry
from .analysis import AnalysisSettings
from .config import (
    BenchConfig,
    ConfigError,
    MetagraphConfig,
    RunSettings,
    load_config,
    load_dotenv,
)
from .gates import GATE_FAILED_EXIT, Gates, evaluate
from .http import HostPacer, Http, Recorder, Replayer, build_client
from .metagraph import MetagraphFailure, MetagraphSummary, display_network, fetch_summaries
from .registry import (
    PublishedOperation,
    RegistryFailure,
    check_endpoints,
    open_endpoint_config,
    read_registry,
    unreadable_netuids,
)
from .report import build_report, finite_json, render_html
from .runner import SuiteResult, run_suite, validate_suites

DEFAULT_CONFIG = Path("configs/bench.toml")

#: Default configs and task sets copied into the wheel (pyproject force-include),
#: so ``pipx install`` users can run without a clone.
BUNDLED_ROOT = Path(__file__).resolve().parent / "_bundled"
#: The checkout an editable install points at (``src/subnetbench`` -> repo root).
_SOURCE_ROOT = Path(__file__).resolve().parents[2]


def _resolve_config(path: Path) -> tuple[Path, bool]:
    """The config to load, and whether it is a bundled default.

    A path that exists is used as given. ``configs/<name>.toml`` that does
    not exist here falls back to the copy shipped with the package (or the
    checkout of an editable install), so the documented commands work from
    any folder.
    """
    if path.is_file() or path.is_absolute() or path.parent != Path("configs"):
        return path, False
    candidates = [BUNDLED_ROOT / "configs" / path.name]
    if (_SOURCE_ROOT / "pyproject.toml").is_file():
        candidates.append(_SOURCE_ROOT / "configs" / path.name)
    for candidate in candidates:
        if candidate.is_file():
            return candidate, True
    return path, False


def _bundled_roots() -> list[Path]:
    """Where ``<bundled>/...`` task paths are looked up: the files shipped in
    the wheel, then the checkout of an editable install."""
    roots = [BUNDLED_ROOT]
    if (_SOURCE_ROOT / "pyproject.toml").is_file():
        roots.append(_SOURCE_ROOT)
    return roots


def _plain(text: str) -> str:
    """Drop control characters (keeping newlines): third-party text such as error
    bodies and on-chain subnet names must not drive the terminal (escape codes)."""
    return "".join(ch for ch in text if ch == "\n" or not unicodedata.category(ch).startswith("C"))


def _out(text: str) -> None:
    print(_plain(text))


def _say(quiet: bool) -> Any:
    def emit(msg: str) -> None:
        if not quiet:
            print(_plain(msg), file=sys.stderr, flush=True)

    return emit


def _project_root(start: Path) -> Path | None:
    for folder in (start.resolve(), *start.resolve().parents):
        if (folder / "pyproject.toml").is_file():
            return folder
    return None


def _portable(path: Path, base: Path) -> str:
    """Path for report files, never revealing the machine's directory layout.

    Relative to the project root (found from the config folder) or to the
    working directory when inside one of them; otherwise ``<external>/name``.
    """
    resolved = path.resolve()
    try:
        return f"<bundled>/{resolved.relative_to(BUNDLED_ROOT).as_posix()}"
    except ValueError:
        pass
    for root in (_project_root(base), Path.cwd().resolve()):
        if root is None:
            continue
        try:
            return str(resolved.relative_to(root)) or "."
        except ValueError:
            continue
    return f"<external>/{resolved.name}"


def _relative(path: Path) -> str:
    """Path relative to the working directory when inside it (for terminal output)."""
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(Path.cwd()))
    except ValueError:
        return str(resolved)


def _config_for_report(cfg: BenchConfig, base: Path, out_dir: Path) -> dict[str, Any]:
    data = cfg.model_dump(mode="json")
    data["output_dir"] = _portable(out_dir, base)
    data["metagraph"]["network"] = display_network(cfg.metagraph.network)
    for suite, original in zip(data["suites"], cfg.suites, strict=True):
        suite["tasks"] = _portable(original.tasks, base)
    return data


def _write(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "report.json"
    html_path = out_dir / "report.html"
    # Strict JSON: a stray NaN or Infinity becomes null instead of an
    # invalid file (allow_nan=False makes any miss here fail loudly).
    text = json.dumps(finite_json(report), indent=2, allow_nan=False)
    json_path.write_text(text + "\n", encoding="utf-8")
    html_path.write_text(render_html(report), encoding="utf-8")
    return json_path, html_path


def _print_summary(report: dict[str, Any]) -> None:
    for suite in report["suites"]:
        _out(f"\n== {suite['name']} ({suite['kind']})")
        labels = {t["target_id"]: t["label"] for t in suite["targets"]}
        for t in suite["targets"]:
            if t["status"] != "ran":
                _out(f"  skipped {t['label']}: {t['skip_reason']}")
        if not suite["summaries"]:
            _out("  nothing measured: no target ran")
            continue
        for tid, s in suite["summaries"].items():
            lat = s["latency_median_s"]
            avail = s["availability"]
            qual = s["quality_mean"]
            avail_txt = f"avail {avail['estimate'] * 100:5.1f}%" if avail else "avail   n/a"
            lat_txt = f"median {lat['estimate'] * 1000:6.0f} ms" if lat else "median    n/a   "
            qual_txt = f"quality {qual['estimate']:.3f}" if qual else "quality n/a"
            _out(f"  {labels.get(tid, tid):40s} {avail_txt}  {lat_txt}  {qual_txt}")
        for metric, v in suite["verdicts"].items():
            if v["ranking"]:
                order = " > ".join(labels.get(t, t) for t in v["ranking"])
                _out(f"  {metric}: ranking {order}")
            else:
                reason = v.get("reason") or "No ranking supported by the data."
                _out(f"  {metric}: {reason}")
    mg = report["metagraph"]
    if mg["subnets"]:
        _out(f"\n== metagraph ({mg['network']})")
        for s in mg["subnets"]:
            _out(
                f"  SN{s['netuid']:<4} {s['name'][:24]:24s} validators {s['validators']:3d}  "
                f"miners {s['miners']:3d} (earning {s['miners_earning']:3d})"
            )
    for f in mg["failures"]:
        _out(f"  SN{f['netuid']}: could not read ({f['error']})")
    reg = report.get("registry")
    if reg:
        _out(f"\n== services registry ({reg['network']})")
        for c in reg["checks"]:
            where = f"{c['method']} {c['url']}"
            if c["status"] == "published":
                who = "owner" if c["owner"] else "validator"
                _out(f"  {c['target_id']:34s} published ({c['auth']}, {who}): {where}")
            else:
                _out(f"  {c['target_id']:34s} {c['status'].replace('_', ' ')}: {where}")
        for f in reg["failures"]:
            _out(f"  SN{f['netuid']}: {f['error']}")


async def _run_suites(
    cfg: BenchConfig,
    *,
    record_dir: Path | None,
    replay_dir: Path | None,
    only: Sequence[str],
    say: Any,
) -> tuple[list[SuiteResult], int]:
    """Run the selected suites; also return how many recorded exchanges went unused."""
    suites = [s for s in cfg.suites if not only or s.name in only]
    unknown = set(only) - {s.name for s in cfg.suites}
    if unknown:
        raise ConfigError(f"unknown suite(s): {', '.join(sorted(unknown))}")
    try:
        replayer = Replayer(replay_dir) if replay_dir else None
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read recording: {exc}") from exc
    pacer = HostPacer(cfg.run.host_min_interval_s, enabled=replayer is None)
    async with build_client(timeout_s=cfg.run.timeout_s, user_agent=cfg.run.user_agent) as client:
        http = Http(client, pacer, replayer=replayer, timeout_s=cfg.run.timeout_s)
        # Every suite's tasks, adapters and options are checked before any
        # traffic, so a typo in a late suite cannot waste an earlier live run.
        validate_suites(suites, http)
        if record_dir is not None:
            http.recorder = Recorder(record_dir)
        results = []
        for suite in suites:
            say(f"suite {suite.name}: {len(suite.targets)} targets")
            results.append(await run_suite(suite, cfg.run, http, progress=say))
            if results[-1].interrupted:
                break
        # Only the selected suites count: a --suite subset of a recording
        # leaves the other suites' exchanges unused by design.
        unused = replayer.remaining_in({s.name for s in suites}) if replayer is not None else 0
        return results, unused


def _without_network_secret(
    failures: Sequence[MetagraphFailure], network: str
) -> list[MetagraphFailure]:
    """Second line of defence: no failure text may carry the raw network URL."""
    shown = display_network(network)
    return [MetagraphFailure(f.netuid, f.error.replace(network, shown)) for f in failures]


def _scrub_network(failures: Sequence[RegistryFailure], network: str) -> list[RegistryFailure]:
    shown = display_network(network)
    return [
        RegistryFailure(f.netuid, f.error.replace(network, shown), f.document_url) for f in failures
    ]


def _registry_section(
    suites: Sequence[SuiteResult], network: str, say: Any
) -> dict[str, Any] | None:
    """The endpoints of every subnet target that ran, checked against the chain's
    services registry. Skipped targets were not benchmarked and are left out."""
    targets = [
        (s.name, t.target_id, t.netuid, t.endpoints)
        for s in suites
        for t in s.targets
        if t.netuid is not None and t.endpoints and t.status == "ran"
    ]
    netuids = sorted({netuid for _, _, netuid, _ in targets})
    if not netuids:
        return None
    say(f"registry: reading the services {len(netuids)} subnet(s) publish on chain")
    found, failures = asyncio.run(read_registry(netuids, network, progress=say))
    failures = _scrub_network(failures, network)
    checks = check_endpoints(targets, found, unreadable_netuids(netuids, found, failures))
    return {
        "network": display_network(network),
        "checks": [c.to_dict() for c in checks],
        "subnets": [_registry_counts(n, found[n]) for n in netuids if n in found],
        "failures": [
            {"netuid": f.netuid, "error": f.error, "document_url": f.document_url} for f in failures
        ],
    }


def _registry_counts(netuid: int, ops: Sequence[PublishedOperation]) -> dict[str, Any]:
    return {
        "netuid": netuid,
        "publishers": len({op.publisher for op in ops}),
        "operations": len(ops),
        "open": sum(op.auth == "open" for op in ops),
        "optional": sum(op.auth == "optional" for op in ops),
        "hotkey": sum(op.auth == "hotkey" for op in ops),
    }


def _metagraph_netuids(cfg: BenchConfig, suites: Sequence[SuiteResult]) -> list[int]:
    netuids = set(cfg.metagraph.netuids)
    if cfg.metagraph.include_benchmarked:
        for suite in suites:
            netuids.update(t.netuid for t in suite.targets if t.netuid is not None)
    return sorted(netuids)


def cmd_run(args: argparse.Namespace) -> int:
    say = _say(args.quiet)
    gates = _gates(args)
    config_path, bundled = _resolve_config(args.config)
    cfg = load_config(config_path, _bundled_roots())
    if bundled:
        say(f"using the bundled {args.config.as_posix()} (none in this folder)")
    if args.repeats is not None:
        # The flag wins over both run.repeats and per-suite repeats.
        cfg = cfg.model_copy(
            update={
                "run": RunSettings.model_validate(
                    {**cfg.run.model_dump(), "repeats": args.repeats}
                ),
                "suites": [s.model_copy(update={"repeats": None}) for s in cfg.suites],
            }
        )
    if cfg.mode == "metagraph-only" and (args.suite or args.replay or args.record):
        raise ConfigError("--suite, --record and --replay do not apply to metagraph-only mode")
    if cfg.mode == "bench" and not cfg.suites and not _metagraph_netuids(cfg, []):
        raise ConfigError("nothing to do: no suites and no metagraph netuids")
    if args.out:
        out_dir = Path(args.out)
    elif bundled:
        # Never write next to the installed package: use ./reports/<name>.
        out_dir = Path("reports") / cfg.output_dir.name
    else:
        out_dir = cfg.output_dir
    base = config_path.parent
    loaded = load_dotenv()
    if loaded:
        say(f"loaded {len(loaded)} variable(s) from .env")
    started = datetime.now(UTC)
    notes: list[str] = []
    suites: list[SuiteResult] = []
    if cfg.mode == "bench" and cfg.suites:
        suites, unused = asyncio.run(
            _run_suites(
                cfg, record_dir=args.record, replay_dir=args.replay, only=args.suite, say=say
            )
        )
        if unused:
            notes.append(
                f"{unused} recorded exchange(s) were not used: the replayed run did "
                "not make every request of the recorded run."
            )
    interrupted = any(s.interrupted for s in suites)
    if interrupted:
        notes.append(
            f"Interrupted during suite {suites[-1].name!r}: results are partial "
            "(completed rounds only pair up); later suites and the metagraph were skipped."
        )
    summaries: list[MetagraphSummary] = []
    failures: list[MetagraphFailure] = []
    if cfg.metagraph.enabled and not args.no_metagraph and not interrupted:
        if args.replay:
            notes.append("Metagraph section omitted: chain reads are not part of a recording.")
        else:
            netuids = _metagraph_netuids(cfg, suites)
            say(
                f"metagraph: reading {len(netuids)} subnet(s) from "
                f"{display_network(cfg.metagraph.network)}"
            )
            try:
                summaries, failures = fetch_summaries(netuids, cfg.metagraph.network, progress=say)
                failures = _without_network_secret(failures, cfg.metagraph.network)
            except KeyboardInterrupt:
                # The suites are complete; keep them rather than lose the run.
                interrupted = True
                notes.append("Interrupted while reading metagraphs: that section is omitted.")
    registry: dict[str, Any] | None = None
    if cfg.registry.enabled and not args.no_registry and suites and not interrupted:
        if args.replay:
            notes.append("Registry check omitted: chain reads are not part of a recording.")
        else:
            try:
                registry = _registry_section(suites, cfg.metagraph.network, say)
            except KeyboardInterrupt:
                interrupted = True
                notes.append("Interrupted while reading the services registry: it is omitted.")
    if cfg.mode == "metagraph-only":
        notes.append("Metagraph-only mode: no subnet service was called.")
    settings = AnalysisSettings(
        alpha=cfg.run.alpha,
        confidence=cfg.run.confidence,
        min_pairs=cfg.run.min_pairs,
        min_tasks=cfg.run.min_tasks,
        min_latency_effect_s=cfg.run.min_latency_effect_ms / 1000.0,
        bootstrap_resamples=cfg.run.bootstrap_resamples,
        seed=cfg.run.seed,
    )
    source = "live" if not args.replay else f"replay of {_portable(Path(args.replay), base)}"
    report = build_report(
        suites=suites,
        settings=settings,
        metagraph_network=(
            display_network(cfg.metagraph.network) if summaries or failures else None
        ),
        metagraph=summaries,
        metagraph_failures=failures,
        data_source=source,
        config=_config_for_report(cfg, base, out_dir),
        started_at=started,
        notes=notes,
        registry=registry,
    )
    json_path, html_path = _write(report, out_dir)
    if not args.quiet:
        _print_summary(report)
    print(f"\nwrote {_relative(json_path)} and {_relative(html_path)}")
    if interrupted:
        return 130
    # Non-zero when nothing usable was measured (every attempt failed, or no
    # metagraph could be read), so scripts and CI notice a dead run.
    answered = any(o.available for s in suites for o in s.observations)
    if not (answered or summaries):
        return 1
    return _apply_gates(report, gates)


def _gates(args: argparse.Namespace) -> Gates:
    return Gates(
        min_availability=args.min_availability,
        max_median_latency_ms=args.max_median_latency_ms,
        fail_on_unpublished=args.fail_on_unpublished,
    )


def _apply_gates(report: dict[str, Any], gates: Gates) -> int:
    if not gates.active:
        return 0
    result = evaluate(report, gates)
    for note in result.notes:
        _out(f"gate note: {_plain(note)}")
    if result.passed:
        _out("gates: passed")
        return 0
    for failure in result.failures:
        _out(f"gate failed: {_plain(failure)}")
    return GATE_FAILED_EXIT


def cmd_check(args: argparse.Namespace) -> int:
    gates = _gates(args)
    if not gates.active:
        raise ConfigError(
            "nothing to check: pass --min-availability, --max-median-latency-ms "
            "and/or --fail-on-unpublished"
        )
    return _apply_gates(_read_report(args.report), gates)


def _read_report(path: str) -> dict[str, Any]:
    try:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    if not isinstance(report, dict) or report.get("schema") != "subnetbench.report/1":
        raise ConfigError(f"{path}: not a subnetbench report")
    return report


def cmd_metagraph(args: argparse.Namespace) -> int:
    say = _say(args.quiet)
    started = datetime.now(UTC)
    summaries, failures = fetch_summaries(sorted(set(args.netuids)), args.network, progress=say)
    failures = _without_network_secret(failures, args.network)
    report = build_report(
        suites=[],
        settings=AnalysisSettings(),
        metagraph_network=display_network(args.network),
        metagraph=summaries,
        metagraph_failures=failures,
        data_source="live",
        config={
            "metagraph": {
                "network": display_network(args.network),
                "netuids": sorted(set(args.netuids)),
            }
        },
        started_at=started,
        notes=["Metagraph-only mode: no subnet service was called."],
    )
    json_path, html_path = _write(report, Path(args.out))
    if not args.quiet:
        _print_summary(report)
    print(f"\nwrote {_relative(json_path)} and {_relative(html_path)}")
    return 0 if summaries else 1


def _operation_line(op: PublishedOperation) -> str:
    return f"  {op.auth:8s} {op.method:6s} {op.url}  ({op.operation_id})"


def cmd_services(args: argparse.Namespace) -> int:
    try:
        checked = MetagraphConfig(network=args.network, netuids=args.netuids)
    except ValueError as exc:
        raise ConfigError(f"invalid arguments: {exc}") from exc
    network, netuids = checked.network, checked.netuids
    say = _say(args.quiet or args.json)
    found, failures = asyncio.run(read_registry(netuids, network, progress=say))
    failures = _scrub_network(failures, network)
    if args.toml:
        return _services_toml(args, found, failures, network)
    if args.open:
        free = ("open", "optional")
        found = {n: [op for op in ops if op.auth in free] for n, ops in found.items()}
    if args.json:
        data = {
            "network": display_network(network),
            "services": {str(n): [op.to_dict() for op in ops] for n, ops in found.items()},
            "failures": [
                {"netuid": f.netuid, "error": f.error, "document_url": f.document_url}
                for f in failures
            ],
        }
        print(json.dumps(data, indent=2))
        return 0 if found else 1
    for netuid in netuids:
        if netuid not in found:
            continue
        ops = found[netuid]
        if not ops:
            what = "no operation without a wallet" if args.open else "no service on chain"
            _out(f"\nSN{netuid}: publishes {what}")
            continue
        _out(f"\nSN{netuid}: {len(ops)} operation(s)" + (" without a wallet" if args.open else ""))
        by_doc: dict[tuple[str, bool], list[PublishedOperation]] = {}
        for op in ops:
            by_doc.setdefault((op.document_url, op.owner), []).append(op)
        for (doc, owner), items in by_doc.items():
            _out(f" {'owner' if owner else 'validator'} service {doc}")
            for op in items:
                _out(_operation_line(op))
    for f in failures:
        where = f" ({f.document_url})" if f.document_url else ""
        _out(f"SN{f.netuid}: {f.error}{where}")
    if found and not args.open:
        _out(
            "\nopen: no wallet or key; optional: free tier, signed for more; "
            "hotkey: signed by a gamma-funded hotkey (costs TAO)."
        )
    return 0 if found else 1


def _services_toml(
    args: argparse.Namespace,
    found: dict[int, list[PublishedOperation]],
    failures: list[RegistryFailure],
    network: str,
) -> int:
    """Print a runnable config for the open GET operations (stdout), problems on stderr."""
    shown = display_network(network)
    command = "subnetbench services " + " ".join(str(n) for n in sorted(set(args.netuids)))
    if network != "finney":
        command += f" --network {shown}"
    text = open_endpoint_config(
        found, shown, network_scrubbed=shown != network, command=command + " --toml"
    )
    for f in failures:
        where = f" ({f.document_url})" if f.document_url else ""
        print(_plain(f"SN{f.netuid}: {f.error}{where}"), file=sys.stderr)
    if text is None:
        print(
            "no open GET operation without path parameters in these subnets' "
            "on-chain services: nothing to benchmark without a wallet",
            file=sys.stderr,
        )
        return 1
    print(text, end="")
    return 0


def cmd_adapters(_args: argparse.Namespace) -> int:
    for name, cls in sorted(registry().items()):
        if cls.generic:
            subnet = "any"
        else:
            subnet = f"SN{cls.netuid}" if cls.netuid is not None else "baseline"
        doc = (cls.__doc__ or "").strip().splitlines()[0] if cls.__doc__ else ""
        print(f"{name:20s} {subnet:9s} {','.join(sorted(cls.kinds)):14s} {doc}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    report = _read_report(args.report)
    out = Path(args.out) if args.out else Path(args.report).with_suffix(".html")
    try:
        html = render_html(report)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        raise ConfigError(
            f"{args.report}: malformed report ({type(exc).__name__}: {exc})"[:300]
        ) from exc
    out.write_text(html, encoding="utf-8")
    print(f"wrote {_relative(out)}")
    return 0


def _repeats(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from exc
    if not 1 <= value <= 1000:
        raise argparse.ArgumentTypeError("must be between 1 and 1000")
    return value


def _fraction(text: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from exc
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError("must be between 0 and 1 (0.95 means 95%)")
    return value


def _milliseconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from exc
    if not math.isfinite(value) or value <= 0 or value > 600_000:
        raise argparse.ArgumentTypeError(f"must be above 0 and at most 600000 ms: {text!r}")
    return value


def _add_gate_flags(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group(f"gates (exit {GATE_FAILED_EXIT} when one fails)")
    g.add_argument(
        "--min-availability",
        type=_fraction,
        metavar="FRACTION",
        help="fail if any target that ran answered less than this fraction (e.g. 0.95)",
    )
    g.add_argument(
        "--max-median-latency-ms",
        type=_milliseconds,
        metavar="MS",
        help="fail if any target's median latency is above this many milliseconds",
    )
    g.add_argument(
        "--fail-on-unpublished",
        action="store_true",
        help="fail if a benchmarked endpoint is not an operation its subnet publishes on chain",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="subnetbench",
        description="Benchmark Bittensor subnet services and summarise subnet metagraphs.",
    )
    parser.add_argument("--version", action="version", version=f"subnetbench {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run the suites in a config file and write reports")
    run.add_argument("-c", "--config", type=Path, default=DEFAULT_CONFIG)
    run.add_argument("-o", "--out", help="output directory (default: from the config)")
    run.add_argument("--suite", action="append", default=[], help="only this suite (repeatable)")
    run.add_argument(
        "--repeats", type=_repeats, help="rounds per suite (1-1000); overrides the config"
    )
    group = run.add_mutually_exclusive_group()
    group.add_argument("--record", type=Path, help="save every HTTP exchange to this directory")
    group.add_argument("--replay", type=Path, help="replay a recording instead of the network")
    run.add_argument("--no-metagraph", action="store_true", help="skip the metagraph section")
    run.add_argument(
        "--no-registry",
        action="store_true",
        help="skip checking target endpoints against the on-chain services registry",
    )
    run.add_argument("-q", "--quiet", action="store_true")
    _add_gate_flags(run)
    run.set_defaults(func=cmd_run)

    ck = sub.add_parser("check", help="apply pass/fail gates to a report.json (for CI and cron)")
    ck.add_argument("report")
    _add_gate_flags(ck)
    ck.set_defaults(func=cmd_check)

    mg = sub.add_parser("metagraph", help="metagraph-only report for some subnets")
    mg.add_argument("netuids", type=int, nargs="+")
    mg.add_argument("--network", default="finney")
    mg.add_argument("-o", "--out", default="reports/metagraph")
    mg.add_argument("-q", "--quiet", action="store_true")
    mg.set_defaults(func=cmd_metagraph)

    sv = sub.add_parser(
        "services", help="list the services subnets publish on chain, and their auth"
    )
    sv.add_argument("netuids", type=int, nargs="+")
    sv.add_argument("--network", default="finney")
    sv.add_argument(
        "--open", action="store_true", help="only operations callable without a gamma-funded hotkey"
    )
    fmt = sv.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="machine-readable output")
    fmt.add_argument(
        "--toml",
        action="store_true",
        help="print a runnable config that benchmarks every open GET operation "
        "(subnetbench services 91 --toml > my.toml; subnetbench run -c my.toml)",
    )
    sv.add_argument("-q", "--quiet", action="store_true")
    sv.set_defaults(func=cmd_services)

    ad = sub.add_parser("adapters", help="list available adapters")
    ad.set_defaults(func=cmd_adapters)

    rd = sub.add_parser("render", help="re-render the HTML from a report.json")
    rd.add_argument("report")
    rd.add_argument("-o", "--out")
    rd.set_defaults(func=cmd_render)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        return int(args.func(args))
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # The reader went away (``subnetbench services 64 | head``): stop
        # quietly, and keep Python from failing again when it flushes stdout.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 141


if __name__ == "__main__":
    raise SystemExit(main())
