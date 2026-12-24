"""Assemble the JSON report. The HTML report is rendered from this dict alone."""

from __future__ import annotations

import math
import platform
import subprocess
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from .. import __version__
from ..analysis import AnalysisSettings, analyse
from ..metagraph import MetagraphFailure, MetagraphSummary
from ..runner import SuiteResult

SCHEMA = "subnetbench.report/1"


def _git_commit() -> str | None:
    """Commit of this source tree, only when running from a subnetbench checkout.

    An installed copy can sit inside some other repository (for example a
    virtualenv in another project); that repository's HEAD is not ours.
    """
    package_dir = Path(__file__).resolve().parent.parent
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
            cwd=package_dir,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    lines = out.stdout.splitlines()
    if len(lines) != 2:
        return None
    top, commit = Path(lines[0]), lines[1]
    # src/subnetbench must belong to this repository's own project.
    if package_dir != (top / "src" / "subnetbench").resolve():
        return None
    return commit or None


def finite_json(value: Any) -> Any:
    """Copy of JSON-like data with NaN and infinities replaced by ``None``."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: finite_json(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [finite_json(v) for v in value]
    return value


def _pkg_version(name: str) -> str | None:
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def _model_key(model_id: str) -> str:
    return model_id.rsplit("/", 1)[-1].lower()


def price_comparison(suites: Sequence[SuiteResult]) -> list[dict[str, Any]]:
    """Published prices of models offered by two or more subnets.

    Model ids are matched exactly after lower-casing and dropping an
    organisation prefix (``deepseek-ai/X`` matches ``x``). Variants such as
    ``-tee`` are kept distinct on purpose.
    """
    offers: dict[str, list[dict[str, Any]]] = {}
    for suite in suites:
        for target in suite.targets:
            prices = target.extra.get("prices_usd_per_mtok")
            if not isinstance(prices, dict) or target.netuid is None:
                continue
            for model_id, price in prices.items():
                offers.setdefault(_model_key(model_id), []).append(
                    {
                        "netuid": target.netuid,
                        "service": target.label,
                        "model_id": model_id,
                        "input_usd_per_mtok": price["input"],
                        "output_usd_per_mtok": price["output"],
                    }
                )
    rows = []
    for key, items in sorted(offers.items()):
        dedup = {(i["netuid"], i["model_id"]): i for i in items}
        if len({i["netuid"] for i in dedup.values()}) >= 2:
            ordered = sorted(dedup.values(), key=lambda i: (i["input_usd_per_mtok"], i["netuid"]))
            rows.append({"model": key, "offers": ordered})
    return rows


def build_report(
    *,
    suites: Sequence[SuiteResult],
    settings: AnalysisSettings,
    metagraph_network: str | None,
    metagraph: Sequence[MetagraphSummary],
    metagraph_failures: Sequence[MetagraphFailure],
    data_source: str,
    config: dict[str, Any],
    started_at: datetime,
    finished_at: datetime | None = None,
    notes: Sequence[str] = (),
    registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    finished = finished_at or datetime.now(UTC)
    suite_dicts = []
    for suite in suites:
        summaries, verdicts = analyse(suite.by_target(), settings)
        suite_dicts.append(
            {
                "name": suite.name,
                "kind": suite.kind,
                "description": suite.description,
                "repeats": suite.repeats,
                "tasks": [
                    {
                        "id": t.id,
                        "description": t.description,
                        "expect": t.expect.model_dump(),
                    }
                    for t in suite.tasks
                ],
                "targets": [
                    {
                        "target_id": t.target_id,
                        "adapter": t.adapter,
                        "netuid": t.netuid,
                        "label": t.label,
                        "description": t.description,
                        "pricing_note": t.pricing_note,
                        "status": t.status,
                        "skip_reason": t.skip_reason,
                        "facts": t.extra,
                        "endpoints": [{"method": m, "url": u} for m, u in t.endpoints],
                    }
                    for t in suite.targets
                ],
                "summaries": {k: v.to_dict() for k, v in summaries.items()},
                "verdicts": {m.value: v.to_dict() for m, v in verdicts.items()},
                "observations": [o.to_dict() for o in suite.observations],
            }
        )
    return {
        "schema": SCHEMA,
        "meta": {
            "tool": "subnetbench",
            "tool_version": __version__,
            "git_commit": _git_commit(),
            "python": platform.python_version(),
            "bittensor_sdk": _pkg_version("bittensor"),
            "httpx": _pkg_version("httpx"),
            "started_at": started_at.isoformat(timespec="seconds"),
            "finished_at": finished.isoformat(timespec="seconds"),
            "data_source": data_source,
            "analysis": {
                "alpha": settings.alpha,
                "confidence": settings.confidence,
                "min_pairs": settings.min_pairs,
                "min_tasks": settings.min_tasks,
                "min_latency_effect_s": settings.min_latency_effect_s,
                "bootstrap_resamples": settings.bootstrap_resamples,
                "seed": settings.seed,
            },
            "config": config,
            "notes": list(notes),
        },
        "suites": suite_dicts,
        "price_comparison": price_comparison(suites),
        "registry": registry,
        "metagraph": {
            "network": metagraph_network,
            "subnets": [m.to_dict() for m in metagraph],
            "failures": [{"netuid": f.netuid, "error": f.error} for f in metagraph_failures],
        },
    }
