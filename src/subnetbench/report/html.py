"""Render the JSON report as one self-contained static HTML page.

No scripts, no external assets. Every value taken from the report is
escaped, because catalog and identity text comes from third parties.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from html import escape
from typing import Any

from ..analysis import format_p

_CSS = """
:root { --fg:#1d232b; --muted:#5b6673; --line:#d9dee4; --bg:#ffffff; --soft:#f4f6f8;
        --good:#1a7f37; --warn:#9a6700; --bad:#cf222e; --accent:#0b5cad; }
@media (prefers-color-scheme: dark) {
  :root { --fg:#e6e9ed; --muted:#9aa5b1; --line:#2f3740; --bg:#0f1317; --soft:#171c21;
          --good:#4ac26b; --warn:#d4a72c; --bad:#ff7b72; --accent:#6cb6ff; } }
* { box-sizing: border-box; }
body { font: 15px/1.5 system-ui, -apple-system, Segoe UI, Roboto, sans-serif; color: var(--fg);
       background: var(--bg); margin: 0 auto; max-width: 1180px; padding: 24px; }
h1 { font-size: 24px; margin: 0 0 4px; } h2 { font-size: 19px; margin: 32px 0 8px; }
h3 { font-size: 16px; margin: 20px 0 6px; }
p, li { max-width: 80ch; } .muted { color: var(--muted); }
table { border-collapse: collapse; width: 100%; margin: 8px 0 16px; font-size: 13.5px; }
th, td { border-bottom: 1px solid var(--line); padding: 6px 8px; text-align: left;
         vertical-align: top; }
th { background: var(--soft); font-weight: 600; } td.num, th.num { text-align: right;
     font-variant-numeric: tabular-nums; white-space: nowrap; }
.banner { padding: 10px 14px; border-radius: 6px; margin: 12px 0; border: 1px solid var(--line);
          background: var(--soft); }
.banner.fixture { border-color: var(--warn); color: var(--warn); font-weight: 600; }
.ok { color: var(--good); } .bad { color: var(--bad); } .warn { color: var(--warn); }
.verdict { border-left: 3px solid var(--line); padding: 4px 12px; margin: 8px 0; }
.verdict.ranked { border-color: var(--good); } .verdict.none { border-color: var(--warn); }
code { background: var(--soft); padding: 1px 4px; border-radius: 3px; font-size: 12.5px; }
details { margin: 6px 0 14px; } summary { cursor: pointer; color: var(--accent); }
"""


def _e(value: Any) -> str:
    return escape("" if value is None else str(value), quote=True)


def _fmt(value: Any, spec: str, scale: float = 1.0) -> str:
    """Format a number from the report; anything else is shown escaped, as text."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return format(value * scale, spec)
    return _e(value)


def _ms(seconds: float | None) -> str:
    return "" if seconds is None else f"{seconds * 1000:.0f}"


def _pct(x: float | None) -> str:
    return "" if x is None else f"{x * 100:.1f}%"


def _num(x: float | None, digits: int = 3) -> str:
    if x is None:
        return ""
    return f"{x:.{digits}g}" if abs(x) < 1e-3 and x != 0 else f"{x:,.{digits}f}"


def _usd(x: float | None) -> str:
    if x is None:
        return "unknown"
    if not isinstance(x, int | float) or isinstance(x, bool):
        return _e(x)
    return "$0" if x == 0 else f"${x:.6f}"


def _cost_coverage(summary: Mapping[str, Any]) -> str:
    """Flag a per-attempt cost that covers only some answered attempts."""
    known = summary.get("cost_known_attempts")
    answered = summary.get("available")
    if not isinstance(known, int) or not isinstance(answered, int) or not known:
        return ""
    if known >= answered:
        return ""
    return f" <span class=muted>(from {known} of {answered} answered)</span>"


def _ci(iv: Mapping[str, float] | None, fmt: Any) -> str:
    if not iv:
        return ""
    return f"{fmt(iv['estimate'])} <span class=muted>[{fmt(iv['low'])}, {fmt(iv['high'])}]</span>"


def _table(headers: list[tuple[str, bool]], rows: Iterable[list[str]]) -> str:
    """Headers are (title, numeric). Cells are already-escaped HTML."""
    head = "".join(f'<th class="{"num" if n else ""}">{_e(h)}</th>' for h, n in headers)
    body = []
    for row in rows:
        cells = []
        for (_, numeric), cell in zip(headers, row, strict=True):
            cells.append(f'<td class="{"num" if numeric else ""}">{cell}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _label(targets: Mapping[str, Mapping[str, Any]], target_id: str) -> str:
    t = targets.get(target_id)
    return _e(t["label"] if t else target_id)


def _verdict(metric: str, verdict: Mapping[str, Any], targets: Mapping[str, Any]) -> str:
    ranking = verdict.get("ranking")
    title = metric.capitalize()
    parts = []
    if ranking:
        items = "".join(f"<li>{_label(targets, t)}</li>" for t in ranking)
        parts.append(f'<div class="verdict ranked"><strong>{_e(title)}: ranking</strong>')
        parts.append(f"<ol>{items}</ol><p class=muted>{_e(verdict['reason'])}</p>")
    else:
        parts.append(f'<div class="verdict none"><strong>{_e(title)}: no ranking</strong>')
        parts.append(f"<p class=muted>{_e(verdict['reason'])}</p>")
        unresolved = verdict.get("unresolved_pairs") or []
        if unresolved:
            lis = "".join(f"<li>{_e(u)}</li>" for u in unresolved)
            parts.append(
                f"<details><summary>Unresolved pairs ({len(unresolved)})</summary>"
                f"<ul>{lis}</ul></details>"
            )
    supported = verdict.get("supported_statements") or []
    if supported:
        lis = "".join(f"<li>{_e(s)}</li>" for s in supported)
        parts.append(f"<p>Supported pairwise statements:</p><ul>{lis}</ul>")
    parts.append("</div>")
    return "".join(parts)


def _pairwise(verdicts: Mapping[str, Any], targets: Mapping[str, Any], ci: str) -> str:
    rows = []
    for metric, v in verdicts.items():
        for c in v.get("comparisons", []):
            eff = c.get("effect_a_minus_b")
            if eff and metric == "latency":
                effect = _ci(eff, lambda x: f"{round(x * 1000) + 0:+d} ms")
            elif eff:
                effect = _ci(eff, lambda x: f"{x:+.3f}")
            else:
                effect = ""
            rows.append(
                [
                    _e(metric),
                    _label(targets, c["a"]),
                    _label(targets, c["b"]),
                    _e(c["n_items"]) + (" tasks" if metric == "quality" else ""),
                    _e(c["test"] or "not tested"),
                    _e(format_p(c["p_value"])),
                    _e(format_p(c["p_adjusted"])),
                    effect,
                    _label(targets, c["better"]) if c["better"] else "",
                ]
            )
    if not rows:
        return ""
    table = _table(
        [
            ("Metric", False),
            ("A", False),
            ("B", False),
            ("Paired n", True),
            ("Test", False),
            ("p", True),
            ("Holm p", True),
            (f"Effect A - B [{ci}]", True),
            ("Better", False),
        ],
        rows,
    )
    return f"<details><summary>All pairwise comparisons</summary>{table}</details>"


def _task_matrix(suite: Mapping[str, Any], targets: Mapping[str, Any], ran: list[str]) -> str:
    cells: dict[tuple[str, str], list[float]] = {}
    errors: dict[tuple[str, str], set[str]] = {}
    for o in suite["observations"]:
        key = (o["task_id"], o["target_id"])
        if o["score"] is not None:
            cells.setdefault(key, []).append(o["score"])
        if o["error"]:
            errors.setdefault(key, set()).add(o["error"])
    rows = []
    for task in suite["tasks"]:
        row = [
            f"<code>{_e(task['id'])}</code><br><span class=muted>{_e(task['description'])}</span>"
        ]
        for tid in ran:
            scores = cells.get((task["id"], tid), [])
            if not scores:
                row.append("<span class=muted>n/a</span>")
                continue
            mean = sum(scores) / len(scores)
            cls = "ok" if mean == 1 else "bad" if mean == 0 else "warn"
            title = "; ".join(sorted(errors.get((task["id"], tid), set())))
            row.append(f'<span class="{cls}" title="{_e(title)}">{mean:.2f}</span>')
        rows.append(row)
    headers = [("Task", False)] + [(targets[t]["label"], True) for t in ran]
    note = (
        "<p class=muted>Mean quality score per task (1 = always correct). Hover a cell "
        "to see error messages.</p>"
    )
    return note + _table(headers, rows)


def _error_details(suite: Mapping[str, Any], targets: Mapping[str, Any]) -> str:
    seen: dict[tuple[str, str], int] = {}
    for o in suite["observations"]:
        if o["error"]:
            key = (o["target_id"], f"{o['error_kind']}: {o['error']}")
            seen[key] = seen.get(key, 0) + 1
    if not seen:
        return ""
    rows = [[_label(targets, t), _e(msg), _e(n)] for (t, msg), n in sorted(seen.items())]
    table = _table([("Target", False), ("Error", False), ("Count", True)], rows)
    return f"<details><summary>Errors ({sum(seen.values())})</summary>{table}</details>"


def _suite(suite: Mapping[str, Any], ci: str) -> str:
    targets = {t["target_id"]: t for t in suite["targets"]}
    ran = [t["target_id"] for t in suite["targets"] if t["status"] == "ran"]
    out = [f"<h2>Suite: {_e(suite['name'])} <span class=muted>({_e(suite['kind'])})</span></h2>"]
    out.append(f"<p>{_e(suite['description'])}</p>")
    out.append(
        f"<p class=muted>{len(suite['tasks'])} tasks x {_e(suite['repeats'])} rounds per "
        "target.</p>"
    )
    rows = []
    for tid in ran:
        t = targets[tid]
        s = suite["summaries"].get(tid)
        if s is None:
            continue
        errs = ", ".join(f"{k} {v}" for k, v in sorted(s["errors"].items()))
        rows.append(
            [
                f"{_e(t['label'])}<br><code>{_e(tid)}</code>",
                _e(f"SN{t['netuid']}" if t["netuid"] is not None else "baseline"),
                _e(s["attempts"]),
                _ci(s["availability"], _pct),
                _ci(s["latency_median_s"], _ms),
                _ms(s["latency_p90_s"]),
                _ci(s["quality_mean"], lambda x: f"{x:.3f}"),
                _usd(s["cost_usd_per_attempt"])
                + _cost_coverage(s)
                + f"<br><span class=muted>{_e(t['pricing_note'])}</span>",
                _e(errs),
            ]
        )
    out.append(
        _table(
            [
                ("Target", False),
                ("Subnet", False),
                ("Attempts", True),
                (f"Availability [{ci}]", True),
                (f"Median latency ms [{ci}]", True),
                ("p90 ms", True),
                (f"Quality [{ci}]", True),
                ("Cost per attempt", False),
                ("Errors", False),
            ],
            rows,
        )
    )
    skipped = [t for t in suite["targets"] if t["status"] != "ran"]
    if skipped:
        lis = "".join(f"<li>{_e(t['label'])}: {_e(t['skip_reason'])}</li>" for t in skipped)
        out.append(f"<p><strong>Skipped (not run, not counted):</strong></p><ul>{lis}</ul>")
    out.append("<h3>Verdicts</h3>")
    for metric in ("availability", "latency", "quality"):
        if metric in suite["verdicts"]:
            out.append(_verdict(metric, suite["verdicts"][metric], targets))
    out.append(_pairwise(suite["verdicts"], targets, ci))
    if ran:
        out.append("<h3>Correctness by task</h3>")
        out.append(_task_matrix(suite, targets, ran))
    out.append(_error_details(suite, targets))
    return "".join(out)


def _ci_label(meta: Mapping[str, Any]) -> str:
    """``95% CI``, from the analysis settings the report was made with."""
    analysis = meta.get("analysis")
    confidence = analysis.get("confidence") if isinstance(analysis, Mapping) else None
    return f"{_fmt(confidence, 'g', 100)}% CI" if confidence is not None else "CI"


def _prices(rows: list[Mapping[str, Any]], chat_ran: bool) -> str:
    if not rows:
        return ""
    body = []
    for row in rows:
        for i, offer in enumerate(row["offers"]):
            body.append(
                [
                    f"<code>{_e(row['model'])}</code>" if i == 0 else "",
                    _e(offer["service"]),
                    f"<code>{_e(offer['model_id'])}</code>",
                    f"${offer['input_usd_per_mtok']:.4g}",
                    f"${offer['output_usd_per_mtok']:.4g}",
                ]
            )
    intro = (
        "<h2>Published prices for models offered by two or more subnets</h2>"
        f"<p>{len(rows)} models are listed by more than one subnet.</p>"
        "<p class=muted>From each subnet's open catalog during this run, in USD per 1M "
        "tokens. List prices only"
        + (
            "; the chat suite above measures delivered speed and quality for the models it ran.</p>"
            if chat_ran
            else ": no chat request was made, so delivered speed and quality at these "
            "prices are not measured here.</p>"
        )
    )
    return (
        intro
        + "<details><summary>Show price table</summary>"
        + _table(
            [
                ("Model", False),
                ("Subnet service", False),
                ("Catalog id", False),
                ("Input", True),
                ("Output", True),
            ],
            body,
        )
        + "</details>"
    )


def _metagraph(mg: Mapping[str, Any]) -> str:
    subnets = mg.get("subnets") or []
    failures = mg.get("failures") or []
    if not subnets and not failures:
        return ""
    rows = []
    for s in subnets:
        rows.append(
            [
                _e(f"SN{s['netuid']}"),
                _e(s["name"]),
                _e(s["block"]),
                _e(f"{s['registered']}/{s['max_uids']}"),
                _e(s["validators"]),
                _e(s["miners"]),
                _e(s["miners_earning"]),
                _num(s["effective_miners"], 1),
                _num(s["incentive_gini"]),
                _pct(s["incentive_top1_share"]),
                _pct(s["validator_stake_top1_share"]),
                _num(s["price_tao_per_alpha"], 4),
                _num(s["tao_in_emission_per_block"], 6),
            ]
        )
    out = [
        f"<h2>Subnet metagraphs <span class=muted>({_e(mg.get('network'))})</span></h2>",
        "<p class=muted>Read from the chain without a wallet. Miners are neurons without a "
        "validator permit. Effective miners is the inverse Herfindahl index of miner "
        "incentive; Gini and top-1 share are computed over all miners, including those "
        "earning nothing.</p>",
        _table(
            [
                ("Subnet", False),
                ("Name", False),
                ("Block", True),
                ("UIDs", True),
                ("Validators", True),
                ("Miners", True),
                ("Earning", True),
                ("Effective miners", True),
                ("Incentive Gini", True),
                ("Top miner share", True),
                ("Top validator stake", True),
                ("Price TAO/alpha", True),
                ("TAO in per block", True),
            ],
            rows,
        ),
    ]
    if failures:
        lis = "".join(f"<li>SN{_e(f['netuid'])}: {_e(f['error'])}</li>" for f in failures)
        out.append(f"<p><strong>Could not read:</strong></p><ul>{lis}</ul>")
    return "".join(out)


def _methods(meta: Mapping[str, Any]) -> str:
    a = meta["analysis"]
    return (
        "<h2>Method</h2><ul>"
        "<li>Each round sends every task once to every target, one target at a time, in a "
        "seeded random order. Rounds pair the targets: the same task at nearly the same "
        "time.</li>"
        "<li>Availability: the service answered in its documented format (a documented "
        "error such as a JSON-RPC error still counts as available, with quality 0). "
        "Wilson intervals; paired comparisons with the exact McNemar test.</li>"
        "<li>Latency: wall time of the full request on answered attempts, after "
        f"{_e(meta['config'].get('run', {}).get('warmup', 1))} unrecorded warm-up request(s) "
        "per target. Medians with percentile bootstrap intervals; paired comparisons with "
        "the Wilcoxon signed-rank test (exact up to 50 pairs).</li>"
        "<li>Quality: mean score per task, averaged over rounds. Pairs are compared per "
        "task (a task's expected answer is fixed, so repeating it adds no independent "
        "evidence), with exact McNemar when every task mean is 0 or 1, otherwise "
        f"Wilcoxon; fewer than {_e(a.get('min_tasks', 'n/a'))} shared tasks are not "
        "tested.</li>"
        f"<li>All pairs of a metric are Holm-adjusted together at alpha = {_e(a['alpha'])}. "
        "Latency differences under "
        f"{_fmt(a.get('min_latency_effect_s', 0), 'g', 1000)} ms count as ties even when "
        "significant. "
        "A ranking is printed only if every pair differs significantly in the order "
        f"shown, and pairs with fewer than {_e(a['min_pairs'])} shared items are never "
        "considered separated. There is no composite score.</li>"
        f"<li>Confidence {_fmt(a['confidence'], 'g', 100)}%, {_e(a['bootstrap_resamples'])} "
        f"bootstrap resamples, seed {_e(a['seed'])}.</li>"
        "<li>Significance comes from the rank test; the effect size shown is the median "
        "(latency) or mean (other metrics) of paired differences with a bootstrap interval. "
        "A pair is separated only when the test, the effect estimate and both ends of "
        "that interval agree on the direction. Statistical significance is not practical "
        "significance: judge the effect size.</li>"
        "<li>Latency is measured from one vantage point and includes its network path; it "
        "says nothing about other locations.</li></ul>"
    )


def render_html(report: Mapping[str, Any]) -> str:
    meta = report["meta"]
    source = meta["data_source"]
    if source == "live":
        banner = (
            f'<div class="banner">Live measurement, {_e(meta["started_at"])} to '
            f"{_e(meta['finished_at'])} UTC.</div>"
        )
    else:
        banner = (
            '<div class="banner fixture">FIXTURE REPLAY: these numbers were replayed from '
            f"recorded responses ({_e(source)}), not measured live.</div>"
        )
    notes = "".join(f"<li>{_e(n)}</li>" for n in meta.get("notes", []))
    parts = [
        "<!doctype html><html lang=en><head><meta charset=utf-8>",
        '<meta name=viewport content="width=device-width, initial-scale=1">',
        "<title>subnetbench report</title>",
        f"<style>{_CSS}</style></head><body>",
        "<h1>subnetbench report</h1>",
        f"<p class=muted>subnetbench {_e(meta['tool_version'])}"
        f"{' at ' + _e(meta['git_commit']) if meta.get('git_commit') else ''}, "
        f"bittensor SDK {_e(meta.get('bittensor_sdk'))}, Python {_e(meta['python'])}.</p>",
        banner,
        f"<ul>{notes}</ul>" if notes else "",
    ]
    ci = _ci_label(meta)
    parts.extend(_suite(s, ci) for s in report["suites"])
    chat_ran = any(
        s.get("kind") == "chat" and any(t.get("status") == "ran" for t in s.get("targets", []))
        for s in report["suites"]
    )
    parts.append(_prices(report.get("price_comparison") or [], chat_ran))
    parts.append(_metagraph(report.get("metagraph") or {}))
    if report["suites"]:
        parts.append(_methods(meta))
    parts.append(
        "<p class=muted>Raw data: <code>report.json</code> next to this file. "
        "Generated by subnetbench (MIT).</p></body></html>"
    )
    return "".join(parts)
