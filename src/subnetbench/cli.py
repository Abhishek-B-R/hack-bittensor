"""Command line interface: ``subnetbench run | metagraph | adapters | render``."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .adapters import registry
from .analysis import AnalysisSettings
from .config import BenchConfig, ConfigError, load_config, load_dotenv
from .http import HostPacer, Http, Recorder, Replayer, build_client
from .metagraph import MetagraphFailure, MetagraphSummary, fetch_summaries
from .report import build_report, render_html
from .runner import SuiteResult, run_suite

DEFAULT_CONFIG = Path("configs/bench.toml")


def _say(quiet: bool) -> Any:
    def emit(msg: str) -> None:
        if not quiet:
            print(msg, file=sys.stderr, flush=True)

    return emit


def _relative(path: Path) -> str:
    """Path relative to the working directory when inside it (keeps reports portable)."""
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(Path.cwd()))
    except ValueError:
        return str(resolved)


def _config_for_report(cfg: BenchConfig) -> dict[str, Any]:
    data = cfg.model_dump(mode="json")
    data["output_dir"] = _relative(cfg.output_dir)
    for suite, original in zip(data["suites"], cfg.suites, strict=True):
        suite["tasks"] = _relative(original.tasks)
    return data


def _write(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "report.json"
    html_path = out_dir / "report.html"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    html_path.write_text(render_html(report), encoding="utf-8")
    return json_path, html_path


def _print_summary(report: dict[str, Any]) -> None:
    for suite in report["suites"]:
        print(f"\n== {suite['name']} ({suite['kind']})")
        labels = {t["target_id"]: t["label"] for t in suite["targets"]}
        for t in suite["targets"]:
            if t["status"] != "ran":
                print(f"  skipped {t['label']}: {t['skip_reason']}")
        for tid, s in suite["summaries"].items():
            lat = s["latency_median_s"]
            avail = s["availability"]
            qual = s["quality_mean"]
            avail_txt = f"avail {avail['estimate'] * 100:5.1f}%" if avail else "avail   n/a"
            lat_txt = f"median {lat['estimate'] * 1000:6.0f} ms" if lat else "median    n/a   "
            qual_txt = f"quality {qual['estimate']:.3f}" if qual else "quality n/a"
            print(f"  {labels.get(tid, tid):40s} {avail_txt}  {lat_txt}  {qual_txt}")
        for metric, v in suite["verdicts"].items():
            if v["ranking"]:
                order = " > ".join(labels.get(t, t) for t in v["ranking"])
                print(f"  {metric}: ranking {order}")
            else:
                print(f"  {metric}: no ranking supported by the data")
    mg = report["metagraph"]
    if mg["subnets"]:
        print(f"\n== metagraph ({mg['network']})")
        for s in mg["subnets"]:
            print(
                f"  SN{s['netuid']:<4} {s['name'][:24]:24s} validators {s['validators']:3d}  "
                f"miners {s['miners']:3d} (earning {s['miners_earning']:3d})"
            )
    for f in mg["failures"]:
        print(f"  SN{f['netuid']}: could not read ({f['error']})")


async def _run_suites(
    cfg: BenchConfig,
    *,
    record_dir: Path | None,
    replay_dir: Path | None,
    only: Sequence[str],
    say: Any,
) -> list[SuiteResult]:
    suites = [s for s in cfg.suites if not only or s.name in only]
    unknown = set(only) - {s.name for s in cfg.suites}
    if unknown:
        raise ConfigError(f"unknown suite(s): {', '.join(sorted(unknown))}")
    recorder = Recorder(record_dir) if record_dir else None
    replayer = Replayer(replay_dir) if replay_dir else None
    pacer = HostPacer(cfg.run.host_min_interval_s, enabled=replayer is None)
    async with build_client(timeout_s=cfg.run.timeout_s, user_agent=cfg.run.user_agent) as client:
        http = Http(client, pacer, recorder=recorder, replayer=replayer)
        results = []
        for suite in suites:
            say(f"suite {suite.name}: {len(suite.targets)} targets")
            results.append(await run_suite(suite, cfg.run, http, progress=say))
        return results


def _metagraph_netuids(cfg: BenchConfig, suites: Sequence[SuiteResult]) -> list[int]:
    netuids = set(cfg.metagraph.netuids)
    if cfg.metagraph.include_benchmarked:
        for suite in suites:
            netuids.update(t.netuid for t in suite.targets if t.netuid is not None)
    return sorted(netuids)


def cmd_run(args: argparse.Namespace) -> int:
    say = _say(args.quiet)
    cfg = load_config(args.config)
    if args.repeats is not None:
        cfg = cfg.model_copy(update={"run": cfg.run.model_copy(update={"repeats": args.repeats})})
    out_dir = Path(args.out) if args.out else cfg.output_dir
    if not out_dir.is_absolute() and not args.out:
        out_dir = (args.config.parent / out_dir).resolve()
    loaded = load_dotenv()
    if loaded:
        say(f"loaded {len(loaded)} variable(s) from .env")
    started = datetime.now(UTC)
    notes: list[str] = []
    suites: list[SuiteResult] = []
    if cfg.mode == "bench" and cfg.suites:
        suites = asyncio.run(
            _run_suites(
                cfg, record_dir=args.record, replay_dir=args.replay, only=args.suite, say=say
            )
        )
    summaries: list[MetagraphSummary] = []
    failures: list[MetagraphFailure] = []
    if cfg.metagraph.enabled and not args.no_metagraph:
        if args.replay:
            notes.append("Metagraph section omitted: chain reads are not part of a recording.")
        else:
            netuids = _metagraph_netuids(cfg, suites)
            say(f"metagraph: reading {len(netuids)} subnet(s) from {cfg.metagraph.network}")
            summaries, failures = fetch_summaries(netuids, cfg.metagraph.network, progress=say)
    if cfg.mode == "metagraph-only":
        notes.append("Metagraph-only mode: no subnet service was called.")
    settings = AnalysisSettings(
        alpha=cfg.run.alpha,
        confidence=cfg.run.confidence,
        min_pairs=cfg.run.min_pairs,
        bootstrap_resamples=cfg.run.bootstrap_resamples,
        seed=cfg.run.seed,
    )
    source = "live" if not args.replay else f"replay of {_relative(Path(args.replay))}"
    report = build_report(
        suites=suites,
        settings=settings,
        metagraph_network=cfg.metagraph.network if summaries or failures else None,
        metagraph=summaries,
        metagraph_failures=failures,
        data_source=source,
        config=_config_for_report(cfg),
        started_at=started,
        notes=notes,
    )
    json_path, html_path = _write(report, out_dir)
    if not args.quiet:
        _print_summary(report)
    print(f"\nwrote {_relative(json_path)} and {_relative(html_path)}")
    nothing = not any(s.observations for s in suites) and not summaries
    return 1 if nothing else 0


def cmd_metagraph(args: argparse.Namespace) -> int:
    say = _say(args.quiet)
    started = datetime.now(UTC)
    summaries, failures = fetch_summaries(sorted(set(args.netuids)), args.network, progress=say)
    report = build_report(
        suites=[],
        settings=AnalysisSettings(),
        metagraph_network=args.network,
        metagraph=summaries,
        metagraph_failures=failures,
        data_source="live",
        config={"metagraph": {"network": args.network, "netuids": sorted(set(args.netuids))}},
        started_at=started,
        notes=["Metagraph-only mode: no subnet service was called."],
    )
    json_path, html_path = _write(report, Path(args.out))
    if not args.quiet:
        _print_summary(report)
    print(f"\nwrote {_relative(json_path)} and {_relative(html_path)}")
    return 0 if summaries else 1


def cmd_adapters(_args: argparse.Namespace) -> int:
    for name, cls in sorted(registry().items()):
        subnet = f"SN{cls.netuid}" if cls.netuid is not None else "baseline"
        doc = (cls.__doc__ or "").strip().splitlines()[0] if cls.__doc__ else ""
        print(f"{name:20s} {subnet:9s} {','.join(sorted(cls.kinds)):14s} {doc}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    if report.get("schema") != "subnetbench.report/1":
        raise ConfigError(f"{args.report}: not a subnetbench report")
    out = Path(args.out) if args.out else Path(args.report).with_suffix(".html")
    out.write_text(render_html(report), encoding="utf-8")
    print(f"wrote {_relative(out)}")
    return 0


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
    run.add_argument("--repeats", type=int, help="override run.repeats")
    group = run.add_mutually_exclusive_group()
    group.add_argument("--record", type=Path, help="save every HTTP exchange to this directory")
    group.add_argument("--replay", type=Path, help="replay a recording instead of the network")
    run.add_argument("--no-metagraph", action="store_true", help="skip the metagraph section")
    run.add_argument("-q", "--quiet", action="store_true")
    run.set_defaults(func=cmd_run)

    mg = sub.add_parser("metagraph", help="metagraph-only report for some subnets")
    mg.add_argument("netuids", type=int, nargs="+")
    mg.add_argument("--network", default="finney")
    mg.add_argument("-o", "--out", default="reports/metagraph")
    mg.add_argument("-q", "--quiet", action="store_true")
    mg.set_defaults(func=cmd_metagraph)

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


if __name__ == "__main__":
    raise SystemExit(main())
