"""Render the JSON report as one self-contained static HTML page.

No scripts, no external assets, no fonts to download. Charts are inline SVG
drawn from the observations in the report. Every value taken from the report
is escaped, because catalog and identity text comes from third parties.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from html import escape
from typing import Any

from ..analysis import format_p

_CSS = """
:root { color-scheme: light dark;
  --fg:#14181f; --muted:#5a6573; --line:#e1e5ea; --bg:#f6f7f9; --card:#ffffff; --soft:#eef1f4;
  --good:#17803d; --warn:#8a5a00; --bad:#c62833; --accent:#2a5bd7; --accent-soft:#e8eefc;
  --base:#6b7686; --warn-soft:#fbf3dc;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }
@media (prefers-color-scheme: dark) {
  :root { --fg:#e8ebef; --muted:#97a3b1; --line:#262d36; --bg:#0c0f13; --card:#12171d;
          --soft:#1a2028; --good:#4ac26b; --warn:#e0b341; --bad:#ff7b72; --accent:#7aa2ff;
          --accent-soft:#16213d; --base:#8a95a6; --warn-soft:#2a2410; } }
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { font: 15px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: var(--fg);
       background: var(--bg); margin: 0; }
.wrap { max-width: 1120px; margin: 0 auto; padding: 20px 16px 56px; }
h1 { font-size: clamp(26px, 5vw, 38px); line-height: 1.1; letter-spacing: -.02em; margin: 8px 0 6px; }
h2 { font-size: 20px; letter-spacing: -.01em; margin: 40px 0 10px; }
h3 { font-size: 13px; margin: 24px 0 8px; text-transform: uppercase; letter-spacing: .06em;
     color: var(--muted); font-weight: 650; }
p, li { max-width: 78ch; } .muted { color: var(--muted); } .small { font-size: 13px; }
a { color: var(--accent); }
.top { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center;
       justify-content: space-between; color: var(--muted); font-size: 13px; }
.brand { font-family: var(--mono); font-weight: 700; color: var(--fg); }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 0; padding: 0; list-style: none; }
.chip { font: 12px/1 var(--mono); padding: 5px 8px; border: 1px solid var(--line);
        border-radius: 999px; background: var(--card); color: var(--muted); }
nav.toc { display: flex; flex-wrap: wrap; gap: 6px; margin: 18px 0 0; }
nav.toc a { font-size: 13px; padding: 5px 10px; border-radius: 999px; background: var(--card);
            border: 1px solid var(--line); text-decoration: none; color: var(--fg); }
.banner { padding: 10px 14px; border-radius: 10px; margin: 14px 0 0; border: 1px solid var(--line);
          background: var(--card); }
.banner.fixture { border-color: var(--warn); color: var(--warn); font-weight: 600;
                  background: var(--warn-soft); }
.hero { margin-top: 22px; background: var(--card); border: 1px solid var(--line);
        border-radius: 16px; padding: 22px 20px; }
.hero h2 { margin: 0 0 4px; font-size: 22px; }
.hero .lede { margin: 0 0 8px; color: var(--muted); }
.suitehead { margin: 18px 0 8px; font-size: 13px; color: var(--muted); }
.suitehead code { color: var(--fg); }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 10px; }
.tile { border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px;
        background: var(--soft); }
.tile.held .v { color: var(--fg); } .tile.ranked .v { color: var(--good); }
.findings { margin: 4px 0 18px; padding-left: 20px; } .findings li { margin: 6px 0; }
.tile .k { font-size: 12px; text-transform: uppercase; letter-spacing: .07em; color: var(--muted); }
.tile .v { font-size: 18px; font-weight: 650; margin: 2px 0 4px; }
.tile .r { font-size: 13px; color: var(--muted); }
.tile .n { font: 12px var(--mono); margin-top: 6px; color: var(--muted); }
.why { margin-top: 18px; border: 1px solid var(--warn); background: var(--warn-soft);
       border-radius: 12px; padding: 14px 16px; }
.why h3 { margin: 0 0 6px; color: var(--warn); } .why p { margin: 6px 0; }
.why ul { margin: 6px 0 0; padding-left: 20px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px;
        margin: 8px 0 16px; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 14px;
        padding: 14px 16px; }
.card.base { background: transparent; border-style: dashed; }
.card h4 { margin: 0; font-size: 15px; line-height: 1.3; }
.card .id { font: 11.5px var(--mono); color: var(--muted); word-break: break-all; }
.pill { display: inline-block; font: 600 11px/1 var(--mono); padding: 4px 7px; border-radius: 6px;
        background: var(--accent-soft); color: var(--accent); margin-bottom: 8px; }
.pill.base { background: var(--soft); color: var(--muted); }
.pill.ok, .pill.warn { white-space: nowrap; }
.pill.ok { background: var(--soft); color: var(--good); }
.pill.warn { background: var(--warn-soft); color: var(--warn); }
.big { font-size: 30px; font-weight: 650; letter-spacing: -.02em; line-height: 1.1;
       font-variant-numeric: tabular-nums; margin-top: 10px; }
.big small { font-size: 13px; font-weight: 500; color: var(--muted); letter-spacing: 0; }
.ciline { font: 12px var(--mono); color: var(--muted); margin-bottom: 10px; }
.stats { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 12px; margin: 0; }
.stats dt { font-size: 11.5px; color: var(--muted); text-transform: uppercase;
            letter-spacing: .05em; }
.stats dd { margin: 0; font-variant-numeric: tabular-nums; font-weight: 600; font-size: 14px; }
.stats dd span { font-weight: 400; color: var(--muted); font-size: 12px; }
.bar { height: 6px; border-radius: 3px; background: var(--soft); margin-top: 4px; overflow: hidden; }
.bar i { display: block; height: 100%; background: var(--accent); }
.panel { background: var(--card); border: 1px solid var(--line); border-radius: 14px;
         padding: 14px 16px; margin: 8px 0 16px; }
.dist .row { padding: 8px 0; border-bottom: 1px solid var(--line); }
.dist .lab { display: flex; justify-content: space-between; gap: 4px 12px; flex-wrap: wrap;
             font-size: 13px; }
.dist .lab b { font-weight: 600; } .dist .lab span { font: 12px var(--mono); color: var(--muted); }
.dist svg { width: 100%; height: auto; display: block; }
.dist .grid-line { stroke: var(--line); stroke-width: 1; }
.dot { fill: var(--accent); fill-opacity: .4; } .dot.base { fill: var(--base); }
.iqr { fill: var(--accent); fill-opacity: .16; } .iqr.base { fill: var(--base); }
.med { stroke: var(--fg); stroke-width: 3; } .ci { stroke: var(--fg); stroke-width: 2; }
.axis { position: relative; height: 22px; margin: 2px 0 6px; font: 11.5px var(--mono);
        color: var(--muted); }
.axis span { position: absolute; transform: translateX(-50%); top: 2px; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 12.5px; color: var(--muted);
          margin: 10px 0 0; }
.tablewrap { overflow-x: auto; -webkit-overflow-scrolling: touch; margin: 8px 0 16px;
             border: 1px solid var(--line); border-radius: 12px; background: var(--card); }
table { border-collapse: collapse; width: 100%; font-size: 13.5px; }
th, td { border-bottom: 1px solid var(--line); padding: 8px 10px; text-align: left;
         vertical-align: top; }
tbody tr:last-child td { border-bottom: 0; }
th { background: var(--soft); font-weight: 600; font-size: 12.5px; white-space: nowrap; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.ok { color: var(--good); } .bad { color: var(--bad); } .warn { color: var(--warn); }
.verdict { border: 1px solid var(--line); padding: 4px 14px; margin: 10px 0;
           background: var(--card); border-radius: 10px; }
code { font: 12.5px var(--mono); background: var(--soft); padding: 1px 5px; border-radius: 4px; }
details { margin: 8px 0 14px; } summary { cursor: pointer; color: var(--accent); font-weight: 550; }
.method li { margin: 6px 0; }
footer { margin-top: 40px; font-size: 13px; color: var(--muted); }
@media (max-width: 520px) { .wrap { padding: 14px 16px 40px; } .hero { padding: 16px 14px; }
  .big { font-size: 26px; } th, td { padding: 7px 8px; } }
@media print {
  :root { --bg:#fff; --card:#fff; --soft:#f2f4f6; --line:#cfd5db; --fg:#111; --muted:#444;
          --accent:#1b3f9e; --warn-soft:#fff; }
  body { font-size: 11.5pt; } .wrap { max-width: none; padding: 0; } nav.toc { display: none; }
  .card, .tile, .panel, .verdict, .why, tr, .dist .row { break-inside: avoid; }
  details > summary { color: var(--fg); }
  details::details-content { content-visibility: visible; display: block; }
  .tablewrap { overflow: visible; } }
"""


def _e(value: Any) -> str:
    return escape("" if value is None else str(value), quote=True)


def _fmt(value: Any, spec: str, scale: float = 1.0) -> str:
    """Format a number from the report; anything else is shown escaped, as text."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return format(value * scale, spec)
    return _e(value)


def _f(value: Any) -> float | None:
    """A finite number, or None: report values are not trusted to be numeric."""
    if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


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
    return (
        f'<div class="tablewrap"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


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


# ----- charts: inline SVG drawn from the observations, no script, no library -----

_W, _PAD = 600, 8


def _quantile(sorted_vals: Sequence[float], q: float) -> float:
    pos = (len(sorted_vals) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _ticks(lo: float, hi: float) -> list[float]:
    """1-2-5 ticks (in ms) inside a log range, thinned to at most six."""
    out: list[float] = []
    decade = 10 ** math.floor(math.log10(lo))
    while decade <= hi:
        out.extend(m * decade for m in (1, 2, 5) if lo <= m * decade <= hi)
        decade *= 10
    while len(out) > 6:
        out = out[::2]
    return out


def _latency_points(suite: Mapping[str, Any]) -> dict[str, list[float]]:
    pts: dict[str, list[float]] = {}
    for o in suite["observations"]:
        v = _f(o.get("latency_s")) if o.get("available") else None
        if v is not None and v > 0:
            pts.setdefault(o["target_id"], []).append(v * 1000)
    return pts


def _distribution(
    suite: Mapping[str, Any], targets: Mapping[str, Any], ran: list[str], ci: str
) -> str:
    """One strip per target: every answered request as a dot, the interquartile
    range as a band, the median as a bar and its bootstrap interval as a whisker,
    all on one shared log axis."""
    pts = _latency_points(suite)
    rows_ids = [t for t in ran if pts.get(t)]
    if not rows_ids:
        return ""
    summaries = suite["summaries"]
    lo_v, hi_v = math.inf, 0.0
    for t in rows_ids:
        lo_v, hi_v = min(lo_v, min(pts[t])), max(hi_v, max(pts[t]))
    lo_v, hi_v = lo_v * 0.85, hi_v * 1.15
    if hi_v <= lo_v * 1.05:
        hi_v = lo_v * 1.5
    span = math.log(hi_v) - math.log(lo_v)

    def x(v: float) -> float:
        v = min(max(v, lo_v), hi_v)
        return _PAD + (math.log(v) - math.log(lo_v)) / span * (_W - 2 * _PAD)

    ticks = _ticks(lo_v, hi_v)
    grid = "".join(
        f'<line class="grid-line" x1="{x(t):.1f}" x2="{x(t):.1f}" y1="0" y2="44"/>' for t in ticks
    )
    rows = []
    for tid in rows_ids:
        vals = sorted(pts[tid])
        base = targets[tid].get("netuid") is None
        k = " base" if base else ""
        s = summaries.get(tid) or {}
        med = s.get("latency_median_s") or {}
        m, lo, hi = (_f(med.get(a)) for a in ("estimate", "low", "high"))
        dots = "".join(
            f'<circle class="dot{k}" cx="{x(v):.1f}" cy="{20 + ((i * 2654435761 % 4294967296) / 4294967296 - 0.5) * 18:.1f}"'
            ' r="2.4"/>'
            for i, v in enumerate(vals)
        )
        q1, q3 = _quantile(vals, 0.25), _quantile(vals, 0.75)
        band = (
            f'<rect class="iqr{k}" x="{x(q1):.1f}" y="9" width="{max(x(q3) - x(q1), 1):.1f}" '
            'height="22" rx="3"/>'
        )
        mark, desc = "", f"{len(vals)} answered requests"
        if m is not None and lo is not None and hi is not None:
            mark = (
                f'<line class="ci" x1="{x(lo * 1000):.1f}" x2="{x(hi * 1000):.1f}" y1="38" y2="38"/>'
                f'<line class="ci" x1="{x(lo * 1000):.1f}" x2="{x(lo * 1000):.1f}" y1="34" y2="42"/>'
                f'<line class="ci" x1="{x(hi * 1000):.1f}" x2="{x(hi * 1000):.1f}" y1="34" y2="42"/>'
                f'<line class="med" x1="{x(m * 1000):.1f}" x2="{x(m * 1000):.1f}" y1="6" y2="34"/>'
            )
            desc += f", median {m * 1000:.0f} ms, {ci} {lo * 1000:.0f} to {hi * 1000:.0f} ms"
        label = _label(targets, tid)
        rows.append(
            f'<div class="row"><div class="lab"><b>{label}</b><span>{_e(desc)}</span></div>'
            f'<svg viewBox="0 0 {_W} 46" role="img" aria-label="{label}: {_e(desc)}">'
            f"{grid}{band}{dots}{mark}</svg></div>"
        )
    axis = "".join(f'<span style="left:{x(t) / _W * 100:.2f}%">{t:g}</span>' for t in ticks)
    return (
        '<h3>Latency distribution</h3><div class="panel dist">'
        + "".join(rows)
        + f'<div class="axis" aria-hidden="true">{axis}</div>'
        '<p class="muted small" style="margin:0">Milliseconds, log scale. One dot per answered '
        "request.</p>"
        '<div class="legend"><span>Shaded band: middle half of requests</span>'
        "<span>Dark bar: median</span>"
        f"<span>Whisker: {_e(ci)} of the median</span></div></div>"
    )


def _cards(suite: Mapping[str, Any], targets: Mapping[str, Any], ran: list[str], ci: str) -> str:
    cards = []
    for tid in ran:
        s = suite["summaries"].get(tid)
        if s is None:
            continue
        t = targets[tid]
        base = t["netuid"] is None
        pill = "baseline" if base else f"SN{t['netuid']}"
        med = s.get("latency_median_s")
        big = f"{_ms(_f(med['estimate']))}<small> ms median</small>" if med else "n/a"
        cirange = (
            f"{ci} {_ms(_f(med['low']))} to {_ms(_f(med['high']))} ms"
            if med and _f(med["low"]) is not None and _f(med["high"]) is not None
            else ""
        )
        av = s.get("availability") or {}
        q = s.get("quality_mean") or {}
        av_est = _f(av.get("estimate"))
        bar = f'<div class="bar"><i style="width:{(av_est or 0) * 100:.0f}%"></i></div>'
        errs = ", ".join(f"{k} {v}" for k, v in sorted(s["errors"].items()))
        cards.append(
            f'<div class="card{" base" if base else ""}">'
            f'<span class="pill{" base" if base else ""}">{_e(pill)}</span>'
            f"<h4>{_e(t['label'])}</h4><div class=id>{_e(tid)}</div>"
            f'<div class="big">{big}</div><div class="ciline">{cirange}</div>'
            "<dl class=stats>"
            f"<div><dt>Availability</dt><dd>{_pct(av_est)}"
            f" <span>{_e(s['available'])}/{_e(s['attempts'])}</span>{bar}</dd></div>"
            f"<div><dt>p90 latency</dt><dd>{_ms(_f(s.get('latency_p90_s')))} ms</dd></div>"
            f"<div><dt>Quality</dt><dd>{_fmt(_f(q.get('estimate')), '.3f')}</dd></div>"
            f"<div><dt>Cost / attempt</dt><dd>{_usd(s['cost_usd_per_attempt'])}"
            f"{_cost_coverage(s)}</dd></div></dl>"
            + (
                f'<p class="muted small" style="margin:10px 0 0">Errors: {_e(errs)}</p>'
                if errs
                else ""
            )
            + "</div>"
        )
    return f'<div class="grid">{"".join(cards)}</div>' if cards else ""


def _suite(suite: Mapping[str, Any], ci: str, idx: int) -> str:
    targets = {t["target_id"]: t for t in suite["targets"]}
    ran = [t["target_id"] for t in suite["targets"] if t["status"] == "ran"]
    out = [
        f"<h2 id=suite-{idx}>Suite: {_e(suite['name'])} "
        f"<span class=muted>({_e(suite['kind'])})</span></h2>"
    ]
    out.append(f"<p>{_e(suite['description'])}</p>")
    out.append(
        f"<p class=muted>{len(suite['tasks'])} tasks x {_e(suite['repeats'])} rounds per "
        "target.</p>"
    )
    out.append(_cards(suite, targets, ran, ci))
    out.append(_distribution(suite, targets, ran, ci))
    out.append("<h3>Comparison table</h3>")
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


def _when(iso: Any) -> str:
    """``2026-12-22T16:07:31+00:00`` as ``22 Dec 2026, 16:07``; anything else unchanged."""
    from datetime import datetime

    try:
        return datetime.fromisoformat(str(iso)).strftime("%d %b %Y, %H:%M").lstrip("0")
    except ValueError:
        return str(iso)


def _findings(report: Mapping[str, Any]) -> str:
    """Plain-language findings taken only from the measured data, no ranking implied."""
    items: list[str] = []
    for s in report["suites"]:
        targets = {t["target_id"]: t for t in s["targets"]}
        meds = []
        for tid, summ in s["summaries"].items():
            m = summ.get("latency_median_s")
            if m and _f(m.get("estimate")) is not None and tid in targets:
                meds.append((_f(m["estimate"]), tid))
        if len(meds) >= 2:
            meds.sort()
            (lo, a), (hi, b) = meds[0], meds[-1]
            sep = sum(
                1
                for c in s["verdicts"].get("latency", {}).get("comparisons", [])
                if c.get("status") == "separated"
            )
            items.append(
                f"<b>{_e(s['name'])}</b>: median latency runs from {_ms(lo)} ms "
                f"({_e(targets[a]['label'])}) to {_ms(hi)} ms ({_e(targets[b]['label'])}); "
                f"{sep} latency pairs are separated by a real margin."
            )
        cells: dict[tuple[str, str], list[float]] = {}
        for o in s["observations"]:
            if o["score"] is not None:
                cells.setdefault((o["task_id"], o["target_id"]), []).append(o["score"])
        for task in s["tasks"]:
            means = {
                tid: sum(v) / len(v) for (tk, tid), v in cells.items() if tk == task["id"] and v
            }
            fail = [targets[t]["label"] for t, m in means.items() if m <= 0.01 and t in targets]
            ok = [targets[t]["label"] for t, m in means.items() if m >= 0.99 and t in targets]
            if fail and ok:
                items.append(
                    f"<b>{_e(s['name'])}</b>: <code>{_e(task['id'])}</code> fails on every try "
                    f"for {_e(', '.join(fail))} and always passes for {_e(', '.join(ok))}. "
                    f"<span class=muted>{_e(task['description'])}</span>"
                )
    registry = _registry_finding(report)
    if registry:
        items.append(registry)
    if not items:
        return ""
    lis = "".join(f"<li>{i}</li>" for i in items)
    return f"<h3>Key findings</h3><ul class=findings>{lis}</ul>"


def _registry_finding(report: Mapping[str, Any]) -> str:
    """One line on the registry check: how many endpoints the chain publishes."""
    reg = report.get("registry")
    checks = reg.get("checks") if isinstance(reg, Mapping) else None
    if not checks:
        return ""
    labels = {t["target_id"]: t["label"] for s in report["suites"] for t in s.get("targets", [])}
    published = sum(c.get("status") == "published" for c in checks)
    missing = [
        labels.get(c.get("target_id"), c.get("target_id"))
        for c in checks
        if c.get("status") == "not_published"
    ]
    text = (
        f"<b>registry</b>: {published} of {len(checks)} benchmarked endpoints are operations "
        "their subnet publishes on chain"
    )
    if missing:
        text += f"; not published: {_e(', '.join(str(m) for m in missing))}"
    return text + "."


def _ci_label(meta: Mapping[str, Any]) -> str:
    """``95% CI``, from the analysis settings the report was made with."""
    analysis = meta.get("analysis")
    confidence = analysis.get("confidence") if isinstance(analysis, Mapping) else None
    return f"{_fmt(confidence, 'g', 100)}% CI" if confidence is not None else "CI"


def _hero(report: Mapping[str, Any]) -> str:
    """The first screen: what the data does and does not support, per suite and metric."""
    a = report["meta"]["analysis"]
    out = [
        '<section class="hero" id=verdict><h2>What the data supports</h2>'
        + _findings(report)
        + '<p class="lede">A ranking is printed only when every pair of targets differs '
        "significantly, by a margin that matters, in the order shown. Otherwise the report "
        "says so and keeps only the statements it can defend.</p>"
    ]
    held: list[tuple[str, str, str]] = []
    for s in report["suites"]:
        out.append(
            f"<div class=suitehead>Suite <code>{_e(s['name'])}</code></div><div class=tiles>"
        )
        for metric in ("availability", "latency", "quality"):
            v = s["verdicts"].get(metric)
            if not v:
                continue
            ranked = bool(v.get("ranking"))
            if not ranked:
                held.append((s["name"], metric, v["reason"]))
            sup = len(v.get("supported_statements") or [])
            unr = len(v.get("unresolved_pairs") or [])
            if ranked:
                headline = "Ranking supported"
            elif sup:
                headline = f"{sup} of {sup + unr} pairs separated"
            else:
                headline = "No ranking"

            out.append(
                f'<div class="tile {"ranked" if ranked else "held"}">'
                f"<div class=k>{_e(metric)}</div>"
                f"<div class=v>{headline}</div>"
                f"<div class=r>{_e(v['reason'])}</div>"
                f"<div class=n>{sup} supported statements, {unr} unresolved pairs</div></div>"
            )
        out.append("</div>")
    if held:
        lis = "".join(f"<li><b>{_e(n)} / {_e(m)}</b>: {_e(r)}</li>" for n, m, r in held)
        out.append(
            '<div class="why" id=why><h3>Why there is no ranking here</h3>'
            "<p>The publication gate holds a ranking back whenever the data cannot support "
            "one. It requires all of the following for every pair of a metric:</p><ul>"
            f"<li>a significant paired difference after Holm correction (alpha = {_e(a['alpha'])})"
            "</li>"
            f"<li>at least {_e(a['min_pairs'])} shared paired items</li>"
            f"<li>for latency, a gap of at least {_fmt(a.get('min_latency_effect_s', 0), 'g', 1000)}"
            " ms, so a real but trivial difference counts as a tie</li></ul>"
            "<p>This run held back:</p>"
            f"<ul>{lis}</ul>"
            "<p>Where the data does support a pairwise statement, it is listed under each "
            "suite's verdicts. There is no composite score to hide behind.</p></div>"
        )
    out.append("</section>")
    return "".join(out)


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
        "<h2 id=prices>Published prices for models offered by two or more subnets</h2>"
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
    cards = []
    rows = []
    for s in subnets:
        top = _f(s["incentive_top1_share"])
        sn = _e(f"SN{s['netuid']}")
        cards.append(
            f'<div class="card"><span class="pill">{sn}</span>'
            f"<h4>{_e(s['name'])}</h4>"
            f'<div class="big">{_num(_f(s["effective_miners"]), 1)}'
            "<small> effective miners</small></div>"
            f'<div class="ciline">{_e(s["miners_earning"])} of {_e(s["miners"])} miners earning</div>'
            "<dl class=stats>"
            f"<div><dt>Incentive Gini</dt><dd>{_num(_f(s['incentive_gini']))}</dd></div>"
            f"<div><dt>Validators</dt><dd>{_e(s['validators'])}</dd></div>"
            f"<div><dt>Top miner share</dt><dd>{_pct(top)}"
            f'<div class="bar"><i style="width:{(top or 0) * 100:.0f}%"></i></div></dd></div>'
            f"<div><dt>Top validator stake</dt><dd>{_pct(_f(s['validator_stake_top1_share']))}"
            "</dd></div></dl></div>"
        )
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
        f"<h2 id=metagraph>Subnet metagraphs <span class=muted>({_e(mg.get('network'))})</span></h2>",
        "<p class=muted>Read from the chain without a wallet. Miners are neurons without a "
        "validator permit. Effective miners is the inverse Herfindahl index of miner "
        "incentive; Gini and top-1 share are computed over all miners, including those "
        "earning nothing.</p>",
        f'<div class="grid">{"".join(cards)}</div>',
        "<details><summary>Full metagraph table</summary>",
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
        "</details>",
    ]
    if failures:
        lis = "".join(f"<li>SN{_e(f['netuid'])}: {_e(f['error'])}</li>" for f in failures)
        out.append(f"<p><strong>Could not read:</strong></p><ul>{lis}</ul>")
    return "".join(out)


_REGISTRY_STATUS = {
    "published": "Published on chain",
    "not_published": "Not published",
    "unknown": "Registry not read",
}


def _registry(reg: Mapping[str, Any] | None, suites: Sequence[Mapping[str, Any]]) -> str:
    if not reg:
        return ""
    labels = {t["target_id"]: t["label"] for s in suites for t in s.get("targets", [])}
    checks = reg.get("checks") or []
    failures = reg.get("failures") or []
    rows = []
    for c in checks:
        status = c.get("status")
        label = _REGISTRY_STATUS.get(status, str(status))
        if status == "published":
            who = "subnet owner" if c.get("owner") else "validator"
            detail = f"<code>{_e(c.get('operation_id'))}</code>, {_e(c.get('auth'))}, {who}"
        else:
            detail = _e(c.get("note"))
        rows.append(
            [
                _e(f"SN{c.get('netuid')}"),
                _e(labels.get(c.get("target_id"), c.get("target_id"))),
                f"<code>{_e(c.get('method'))} {_e(c.get('url'))}</code>",
                f'<span class="pill {"ok" if status == "published" else "warn"}">{_e(label)}</span>',
                detail,
            ]
        )
    published = sum(c.get("status") == "published" for c in checks)
    subnets = reg.get("subnets") or []
    counts = "; ".join(
        f"SN{_e(s.get('netuid'))}: {_e(s.get('operations'))} operations, {_e(s.get('open'))} open"
        for s in subnets
    )
    out = [
        f"<h2 id=registry>Endpoints in the on-chain services registry "
        f"<span class=muted>({_e(reg.get('network'))})</span></h2>",
        f"<p>{published} of {len(checks)} benchmarked endpoints are operations their subnet "
        "publishes on chain, read with the bittensor SDK at the end of this run. "
        "<em>open</em> needs no wallet; <em>optional</em> is a free tier that a signed "
        "request upgrades; <em>hotkey</em> must be signed by a gamma-funded hotkey. "
        "An endpoint that is not published is called from the adapter's own source "
        "(for example a regional gateway the subnet documents elsewhere).</p>",
        _table(
            [
                ("Subnet", False),
                ("Target", False),
                ("Endpoint", False),
                ("Status", False),
                ("Operation, auth, publisher", False),
            ],
            rows,
        ),
    ]
    if counts:
        out.append(f"<p class=muted>Published operations: {counts}.</p>")
    if failures:
        lis = "".join(
            f"<li>SN{_e(f.get('netuid'))}: {_e(f.get('error'))}"
            + (f" (<code>{_e(f.get('document_url'))}</code>)" if f.get("document_url") else "")
            + "</li>"
            for f in failures
        )
        out.append(f"<p><strong>Registry problems:</strong></p><ul>{lis}</ul>")
    return "".join(out)


def _methods(meta: Mapping[str, Any]) -> str:
    a = meta["analysis"]
    return (
        "<h2 id=method>Methodology and caveats</h2><ul class=method>"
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
            f'<div class="banner">Live measurement, {_e(_when(meta["started_at"]))} to '
            f"{_e(_when(meta['finished_at']).split(', ')[-1])} UTC.</div>"
        )
    else:
        banner = (
            '<div class="banner fixture">FIXTURE REPLAY: these numbers were replayed from '
            f"recorded responses ({_e(source)}), not measured live.</div>"
        )
    notes = "".join(f"<li>{_e(n)}</li>" for n in meta.get("notes", []))
    commit = (
        f"<li class=chip>commit {_e(meta['git_commit'])}</li>" if meta.get("git_commit") else ""
    )
    chips = (
        f"<ul class=chips><li class=chip>v{_e(meta['tool_version'])}</li>{commit}"
        f"<li class=chip>bittensor SDK {_e(meta.get('bittensor_sdk'))}</li>"
        f"<li class=chip>Python {_e(meta['python'])}</li></ul>"
    )
    suites = report["suites"]
    toc = (
        "<nav class=toc aria-label=Sections>"
        + ("<a href=#verdict>Verdict</a>" if suites else "")
        + "".join(f"<a href=#suite-{i}>{_e(s['name'])}</a>" for i, s in enumerate(suites))
        + ("<a href=#registry>Registry</a>" if report.get("registry") else "")
        + ("<a href=#prices>Prices</a>" if report.get("price_comparison") else "")
        + ("<a href=#metagraph>Metagraphs</a>" if report.get("metagraph") else "")
        + ("<a href=#method>Method</a>" if suites else "")
        + "</nav>"
    )
    parts = [
        "<!doctype html><html lang=en><head><meta charset=utf-8>",
        '<meta name=viewport content="width=device-width, initial-scale=1">',
        '<meta name=color-scheme content="light dark">',
        '<link rel=icon href="data:,">',
        "<title>subnetbench report</title>",
        f"<style>{_CSS}</style></head><body><div class=wrap>",
        "<div class=top><span class=brand>subnetbench</span><span>Bittensor subnet service "
        "benchmark</span></div>",
        "<h1>subnetbench report</h1>",
        chips,
        banner,
        f"<ul>{notes}</ul>" if notes else "",
        toc,
    ]
    ci = _ci_label(meta)
    if suites:
        parts.append(_hero(report))
    parts.extend(_suite(s, ci, i) for i, s in enumerate(suites))
    chat_ran = any(
        s.get("kind") == "chat" and any(t.get("status") == "ran" for t in s.get("targets", []))
        for s in suites
    )
    parts.append(_registry(report.get("registry"), suites))
    parts.append(_prices(report.get("price_comparison") or [], chat_ran))
    parts.append(_metagraph(report.get("metagraph") or {}))
    if suites:
        parts.append(_methods(meta))
    parts.append(
        "<footer>Raw data: <code>report.json</code> next to this file. "
        "Generated by subnetbench (MIT).</footer></div></body></html>"
    )
    return "".join(parts)
