"""Pass or fail checks on a finished report, for scripts, cron jobs and CI.

A report is descriptive; a gate turns it into an exit code. The gates are
deliberately few and literal, so a failing job says exactly which target and
which threshold:

* ``min_availability``: every target that ran must have answered at least
  this fraction of its attempts (the point estimate, not the interval).
* ``max_median_latency_ms``: every target with latency data must have a
  median at or below this many milliseconds (the point estimate). A target
  that never answered has no latency; the availability gate covers it.
* ``fail_on_unpublished``: every benchmarked endpoint must be an operation
  its subnet publishes in the on-chain services registry. An endpoint whose
  registry could not be read (status ``unknown``) is reported but does not
  fail the gate, because a chain outage says nothing about the subnet.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

#: Exit code of ``subnetbench run`` and ``subnetbench check`` when a gate fails.
GATE_FAILED_EXIT = 3


@dataclass(frozen=True, slots=True)
class Gates:
    min_availability: float | None = None
    max_median_latency_ms: float | None = None
    fail_on_unpublished: bool = False

    @property
    def active(self) -> bool:
        return (
            self.min_availability is not None
            or self.max_median_latency_ms is not None
            or self.fail_on_unpublished
        )


@dataclass(frozen=True, slots=True)
class GateResult:
    failures: tuple[str, ...]
    notes: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.failures


def _labels(suite: Mapping[str, Any]) -> dict[str, str]:
    return {str(t["target_id"]): str(t.get("label") or t["target_id"]) for t in suite["targets"]}


def evaluate(report: Mapping[str, Any], gates: Gates) -> GateResult:
    """Apply ``gates`` to a report dict as written to ``report.json``."""
    failures: list[str] = []
    notes: list[str] = []
    if gates.min_availability is not None:
        threshold = gates.min_availability
        checked = 0
        for suite in report.get("suites", []):
            labels = _labels(suite)
            for tid, summary in suite.get("summaries", {}).items():
                avail = summary.get("availability")
                if not avail:
                    continue
                checked += 1
                if avail["estimate"] < threshold:
                    counts = ""
                    if "available" in summary and "attempts" in summary:
                        counts = f" ({summary['available']} of {summary['attempts']})"
                    failures.append(
                        f"availability {avail['estimate'] * 100:.2f}%{counts} below "
                        f"{threshold * 100:.2f}%: {labels.get(tid, tid)} ({suite['name']})"
                    )
        if not checked:
            failures.append("availability gate: no target was measured")
    if gates.max_median_latency_ms is not None:
        limit_ms = gates.max_median_latency_ms
        measured = 0
        for suite in report.get("suites", []):
            labels = _labels(suite)
            for tid, summary in suite.get("summaries", {}).items():
                median = summary.get("latency_median_s")
                if not median:
                    continue
                measured += 1
                median_ms = median["estimate"] * 1000
                if median_ms > limit_ms:
                    failures.append(
                        f"median latency {median_ms:.0f} ms above {limit_ms:g} ms: "
                        f"{labels.get(tid, tid)} ({suite['name']})"
                    )
        if not measured:
            failures.append("latency gate: no target has latency data")
    if gates.fail_on_unpublished:
        reg = report.get("registry")
        if not reg:
            failures.append(
                "registry gate: the report has no registry section "
                "(run without --no-registry, and not from a replay)"
            )
        else:
            for check in reg.get("checks", []):
                where = f"{check['method']} {check['url']} ({check['target_id']})"
                if check["status"] == "not_published":
                    failures.append(f"not published on chain by SN{check['netuid']}: {where}")
                elif check["status"] == "unknown":
                    notes.append(f"registry unreadable for SN{check['netuid']}: {where}")
    return GateResult(failures=tuple(failures), notes=tuple(notes))
