"""The HTML report: self-contained, honest about held rankings, charts from real data."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from subnetbench.report import render_html

ROOT = Path(__file__).resolve().parents[1]


def _sample() -> dict:  # type: ignore[type-arg]
    return json.loads((ROOT / "reports" / "sample" / "report.json").read_text(encoding="utf-8"))


def test_report_is_self_contained() -> None:
    html = render_html(_sample())
    assert "<script" not in html.lower()
    assert not re.search(r"(src|href)=[\"']?https?://", html)
    assert "@import" not in html and "url(" not in html


def test_verdict_and_gate_explanation_shown_when_rankings_are_held() -> None:
    html = render_html(_sample())
    assert "What the data supports" in html
    assert "Why there is no ranking here" in html
    assert html.count("No ranking") >= 6


def test_gate_explanation_absent_when_everything_is_ranked() -> None:
    report = copy.deepcopy(_sample())
    for suite in report["suites"]:
        order = [t["target_id"] for t in suite["targets"]]
        for v in suite["verdicts"].values():
            v["ranking"] = order
    html = render_html(report)
    assert "Why there is no ranking here" not in html
    assert "Ranking supported" in html


def test_latency_chart_draws_one_dot_per_answered_request() -> None:
    report = _sample()
    html = render_html(report)
    answered = sum(
        1
        for s in report["suites"]
        for o in s["observations"]
        if o["available"] and o["latency_s"] is not None
    )
    assert html.count('<circle class="dot') == answered
    assert html.count("Latency distribution") == len(report["suites"])
    assert "viewBox" in html


def test_chart_survives_a_suite_with_no_latency_data() -> None:
    report = copy.deepcopy(_sample())
    for o in report["suites"][0]["observations"]:
        o["available"] = False
        o["latency_s"] = None
    html = render_html(report)
    assert "Suite: bittensor-rpc" in html


def test_charts_ignore_non_numeric_values() -> None:
    report = copy.deepcopy(_sample())
    report["suites"][0]["observations"][0]["latency_s"] = "<b>x</b>"
    report["suites"][0]["summaries"]["sn19-blockmachine.dynamic"]["latency_median_s"]["low"] = None
    html = render_html(report)
    assert "<b>x</b>" not in html


def test_site_copies_match_committed_samples() -> None:
    for name in ("sample", "sample-india", "sample-2026-12-24", "sample-2026-12-30"):
        for f in ("report.html", "report.json"):
            src = ROOT / "reports" / name / f
            assert (ROOT / "site" / name / f).read_bytes() == src.read_bytes(), (name, f)


def test_committed_sample_html_is_current_renderer_output() -> None:
    for name in ("sample", "sample-india", "sample-2026-12-24", "sample-2026-12-30"):
        report = json.loads((ROOT / "reports" / name / "report.json").read_text(encoding="utf-8"))
        html = (ROOT / "reports" / name / "report.html").read_text(encoding="utf-8")
        assert html == render_html(report), name
