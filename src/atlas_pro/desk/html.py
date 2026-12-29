"""Write a report as one self-contained HTML file: no server, no network, no trackers.

The page is plain HTML that reads fine without JavaScript. ``web/report.js`` adds
the sliders, source pop-overs and tooltips, and ``web/report.css`` holds all the
styling, so most visual changes need no Python.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
from importlib.resources import files

from .agents import NEGATIVE, NEUTRAL, POSITIVE, Check, roster, summary_line, tally
from .facts import Fact, format_value
from .report import COUNCIL, DISCLAIMER, TABLE, Report, _states, price_story, to_dict
from .valuation import SCENARIOS

REPO = "https://github.com/RyanYang053/50agent-invest-system"
SYMBOL = {
    POSITIVE: "+",
    NEUTRAL: "=",
    NEGATIVE: "\u2212",
    "input": "\u2026",
    "model": "\u2026",
    "refused": "\u00d7",
    "done": "\u2022",
}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _asset(name: str) -> str:
    return files("atlas_pro").joinpath("desk", "web", name).read_text(encoding="utf-8")


def _hash(text: str) -> str:
    return f"'sha256-{base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()}'"


def page(title: str, body: str, *, script: str = "", data: dict | None = None, forms: bool = False) -> str:
    """Wrap a body in the shared page shell. Only the bundled script may run."""
    payload = (
        ""
        if data is None
        else f'<script type="application/json" id="data">{json.dumps(data, allow_nan=False).replace("<", chr(92) + "u003c")}</script>'
    )
    policy = f"default-src 'none'; style-src 'unsafe-inline'; script-src {_hash(script) if script else chr(39) + 'none' + chr(39)}; base-uri 'none'; form-action {chr(39) + 'self' + chr(39) if forms else chr(39) + 'none' + chr(39)}"
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{esc(policy)}">\n<meta name="referrer" content="no-referrer">\n'
        f"<title>{esc(title)}</title>\n<style>\n{_asset('report.css')}</style>\n</head>\n<body>\n{body}\n{payload}\n"
        + (f"<script>{script}</script>\n" if script else "")
        + "</body>\n</html>\n"
    )


def _number(fact: Fact | None) -> str:
    return (
        ""
        if fact is None
        else f'<button type="button" class="fact" data-fact="{esc(fact.id)}">{esc(fact.text())}</button>'
    )


def _cites(ids) -> str:
    return "".join(f'<button type="button" class="fact cite" data-fact="{esc(i)}">{esc(i)}</button>' for i in ids)


def render_html(report: Report, *, home: str = "") -> str:
    desk = report.desk
    book = desk.book
    newest = desk.fact("revenue") or desk.fact("net_income")
    back = f'<a href="{esc(home)}"><b>Atlas</b></a>' if home else "<b>Atlas</b>"
    parts = [
        f'<header class="top">{back}<span>{esc(report.origin)}, as known on {esc(report.asof)}</span><button class="plain push" id="theme" type="button">Light / dark</button></header>',
        "<main>",
        f'<div class="lead"><h1>{esc(book.name)} <span class="soft">{esc(book.ticker)}, figures to {esc(newest.end)}</span></h1>'
        f'<p class="say">{esc(summary_line(desk))}</p><p class="story">{esc(price_story(desk))}</p></div>',
        _valuation(report),
        _seats(report),
        _memos(report),
        _council(report),
        _history(report),
        _facts(report),
        "</main>",
        f"<footer><p>{esc(DISCLAIMER)}</p><p>Figures come from company filings on SEC EDGAR and are machine-read; check them against the filing before relying on them. "
        f'Made with <a href="{REPO}">Atlas</a>, open source under the MIT License.</p></footer>',
    ]
    return page(
        f"{book.name} ({book.ticker}): Atlas report",
        "\n".join(p for p in parts if p),
        script=_asset("report.js"),
        data=_data(report),
    )


def _data(report: Report) -> dict:
    """Only what the script needs. The full dataset is available with --json."""
    full, v = to_dict(report), report.desk.valuation
    methods = {p["id"]: p["method"] for p in roster()}
    keep = ("role", "team", "status", "stance", "headline", "evidence")
    history = [report.desk.fact(f"revenue_cagr_{n}y", "latest") for n in (3, 5, 9)]
    return {
        "facts": full["facts"],
        "findings": {
            f["agent_id"]: {**{k: f[k] for k in keep}, "method": methods[f["agent_id"]]} for f in full["findings"]
        },
        "model": v.shared if v.ok else None,
        "plans": {
            k: {
                "growth": d["first_year_growth"],
                "margin": d["final_margin"],
                "terminal": d["terminal_growth"],
                "wacc": v.shared["wacc"],
            }
            for k, d in v.drivers.items()
        },
        "history": [{"label": f"Actual, last {f.label.split(', ')[-1]}", "value": f.value} for f in history if f],
    }


def _valuation(report: Report) -> str:
    v = report.desk.valuation
    if not v.ok:
        return f'<section><h2>No valuation</h2><p class="intro">{esc(v.withheld)}</p></section>'
    drivers, shared = v.drivers["base"], v.shared
    price = "" if v.price is None else f"{v.price.value:g}"
    source = "" if v.price is None else f"{v.price.source}{', ' + v.price.asof if v.price.asof else ''}"

    def slider(key: str, label: str, value: float, low: float, high: float) -> str:
        shown = min(max(round(value * 200) / 2, low), high)
        return f'<label><span>{label}<output class="num" id="{key}-out" for="{key}">{value:.1%}</output></span><input type="range" id="{key}" min="{low}" max="{high}" step="0.5" value="{shown:g}"></label>'

    cases = "".join(
        f'<div class="dot" id="dot-{k}"></div><div class="tag case{"" if k == "base" else " side"}" id="tag-{k}">{k}<b class="num">{format_value(v.values[k], "USD/share")}</b></div>'
        for k in SCENARIOS
    )
    overridden = f" You set: {', '.join(shared['overridden'])}." if shared["overridden"] else ""
    return (
        '<section><h2>What the price has to believe</h2><p class="intro">Three cash-flow cases built from the company\u2019s own history. '
        "They are starting points, not forecasts: move the sliders to put in your own view.</p>"
        '<div class="value"><div><div class="ruler" aria-hidden="true"><div class="axis"></div><div class="span" id="span"></div><div class="mark" id="mark"></div>'
        f'<div class="tag price" id="tag-price">price<b class="num">{esc(price)}</b></div>{cases}</div><h3 style="margin-top:20px">Revenue growth a year</h3><div class="bars" id="bars"></div>{_grid(report)}</div>'
        f'<div class="knobs"><div class="soft small">Base value per share</div><div class="result" id="result">{format_value(v.values["base"], "USD/share")}</div><div id="gap" class="soft">&nbsp;</div>'
        + slider("growth", "Growth in year 1, fading after", drivers["first_year_growth"], -15, 60)
        + slider("margin", "Operating margin in year 10", drivers["final_margin"], 1, 80)
        + slider("wacc", "Cost of capital", shared["wacc"], 6, 16)
        + slider("terminal", "Growth after year 10", drivers["terminal_growth"], 0, 4)
        + f'<div class="row"><label>Share price, USD<input type="number" id="price" min="0" step="any" inputmode="decimal" value="{esc(price)}"></label><button type="button" class="plain" id="reset" hidden>Reset</button></div>'
        f'<p class="soft small" style="margin-top:12px">{esc("Price " + source + ". " if source else "")}Held fixed: tax {shared["tax"]:.0%}, depreciation {shared["da_rate"]:.1%} of revenue, '
        f"capex fading from {shared['capex_first']:.1%} to {shared['capex_final']:.1%}.{esc(overridden)} The votes below use the values this report was made with.</p></div></div></section>"
    )


def _grid(report: Report) -> str:
    """Value per share when cost of capital and margin are both different."""
    table, price = report.desk.valuation.sensitivity, report.desk.valuation.price
    head = "".join(f"<th>{m:.0%}</th>" for m in table["margin"])
    rows = []
    for rate, values in zip(table["wacc"], table["values"], strict=True):
        cells = "".join(
            f"<td{' class=here' if i == 2 and abs(rate - table['wacc'][2]) < 1e-9 else ''}>{'n/a' if v is None else format_value(v, 'USD/share')}</td>"
            for i, v in enumerate(values)
        )
        rows.append(f"<tr><td>{rate:.1%}</td>{cells}</tr>")
    note = "" if price is None else f" The price is {format_value(price.value, 'USD/share')}."
    return (
        f'<div class="grid"><h3>If two assumptions are off at once</h3><p class="soft small">Base value per share by cost of capital (down) and year-10 margin (across).{note}</p>'
        f'<div class="scroll"><table><thead><tr><th></th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div></div>'
    )


def _seats(report: Report) -> str:
    desk = report.desk
    teams: dict[str, list] = {}
    for finding in desk.findings.values():
        teams.setdefault(finding.team, []).append(finding)
    columns = []
    for team, members in teams.items():
        tiles = []
        for f in members:
            look = f.stance if f.stance else "idle" if f.status in ("input", "model") else ""
            tiles.append(
                f'<button type="button" class="seat {look}" data-agent="{f.agent_id}" aria-pressed="false"><span>{esc(f.role)}</span><i aria-label="{esc(f.stance or f.status)}">{SYMBOL[f.stance or f.status]}</i></button>'
            )
        columns.append(f'<div class="team"><h3>{esc(team)}</h3>{"".join(tiles)}</div>')
    states, votes = _states(desk), tally(desk)
    return (
        f'<section><h2>The desk: 50 agents, {states["done"]} with something to say</h2><p class="intro">Each agent applies a fixed method to the filings. '
        f"{states['input']} are waiting for data this report does not have, such as your holdings. Agents that lack evidence say so instead of guessing.</p>"
        f'<div class="seats">{"".join(columns)}</div><div class="key"><span><i class="p">+</i>{votes[POSITIVE]} positive</span><span><i>=</i>{votes[NEUTRAL]} neutral</span>'
        f'<span><i class="n">\u2212</i>{votes[NEGATIVE]} negative</span><span><i>\u2022</i>reports, no vote</span><span><i>\u00d7</i>{states["refused"]} refuse by design</span><span><i>\u2026</i>{states["input"] + states["model"]} waiting</span></div>'
        '<div class="detail" id="detail" aria-live="polite"></div></section>'
    )


def _memos(report: Report) -> str:
    panel = report.panel
    if panel is None:
        return ""
    blocks = []
    for m in panel.memos:
        body = f'<p class="soft">No memo: {esc(m.error)}</p>' if m.error else ""
        body += f'<p class="head">{esc(m.headline)}</p>' if m.headline else ""
        rows = [f"<li>{esc(c.text)}<br>{_cites(c.evidence)}</li>" for c in m.claims]
        rows += [
            f'<li class="cut"><del>{esc(s.text)}</del><br><span class="why">Struck out: {esc(s.reason)}.</span></li>'
            for s in m.struck
        ]
        body += f"<ul>{''.join(rows)}</ul>" if rows else ""
        body += (
            f'<p class="soft small" style="margin-top:12px">Still open: {esc(" ".join(m.questions))}</p>'
            if m.questions
            else ""
        )
        blocks.append(
            f'<article class="memo"><div><h3>{esc(m.role)}</h3><div class="soft small">{m.agent_id}</div></div><div>{body}</div></article>'
        )
    return (
        f'<section><h2>What the model wrote, after fact-checking</h2><p class="intro">{panel.kept} claims kept, {panel.struck} struck out. Written by {esc(panel.model)}. '
        "Code checks every number against the facts each claim cites and strikes out what does not match. It cannot check whether the reasoning is good.</p>"
        f'<div class="memos">{"".join(blocks)}</div></section>'
    )


def _check_row(check: Check) -> str:
    look, mark = {True: ("y", "\u2713"), False: ("x", "\u2717"), None: ("q", "?")}[check.passed]
    if check.fact and check.shown:
        shown = f'<button type="button" class="fact shown" data-fact="{esc(check.fact)}">{esc(check.shown)}</button>'
    else:
        shown = f'<span class="shown">{esc(check.shown or "no data")}</span>'
    return f'<li><span class="{look}">{mark}</span><span>{esc(check.label)}</span>{shown}</li>'


def _council(report: Report) -> str:
    desk, blocks = report.desk, []
    for agent_id in COUNCIL:
        f = desk.findings[agent_id]
        if not f.checks:
            continue
        rows = "".join(_check_row(c) for c in f.checks)
        verdict = f.headline.split(". Fails")[0].rstrip(".")
        blocks.append(
            f'<div><h3>{esc(f.role)}</h3><p class="soft small">{esc(verdict)}</p><ul class="checks">{rows}</ul></div>'
        )
    if not blocks:
        return ""
    return (
        '<section><h2>Five investors\u2019 checklists</h2><p class="intro">Fixed rules inspired by published investment methods. Not the opinions of the people named.</p>'
        f'<div class="council">{"".join(blocks)}</div></section>'
    )


# --- fact check page ----------------------------------------------------------

LABELS = {"ok": "Matches", "close": "Close", "wrong": "Wrong", "unchecked": "Not checked"}


def marked_text(text: str, verdicts: list) -> str:
    """The pasted text with every number highlighted and corrections written in."""
    out, at = [], 0
    for v in sorted(verdicts, key=lambda v: v.number.start):
        out.append(esc(text[at : v.number.start]))
        title = (
            f"{LABELS[v.status]}: {v.fact.label}, {v.fact.period}, {v.filed}"
            if v.fact
            else f"{LABELS[v.status]}: {v.reason}"
        )
        out.append(f'<mark class="{v.status}" title="{esc(title)}">{esc(text[v.number.start : v.number.end])}</mark>')
        if v.status == "wrong" and v.fact:
            out.append(f'<span class="filed">{esc(v.filed)}</span>')
        at = v.number.end
    return "".join([*out, esc(text[at:])])


def check_section(report: Report, text: str, verdicts: list) -> str:
    book = report.desk.book
    count = {k: sum(v.status == k for v in verdicts) for k in LABELS}
    rows = "".join(
        f'<tr><td class="{v.status}">{LABELS[v.status]}</td><td>{esc(v.number.text)}</td><td>{esc(v.filed)}</td>'
        f"<td>{esc(f'{v.fact.label}, {v.fact.period}') if v.fact else ''}{esc('. ' if v.fact and v.reason else '')}{esc(v.reason)}"
        + (f' <a href="{esc(book.filing_url(v.fact.accession))}">filing</a>' if v.fact and v.fact.accession else "")
        + "</td></tr>"
        for v in verdicts
    )
    if not verdicts:
        return "<section><h2>No numbers to check</h2><p class='intro'>The text states no quantities.</p></section>"
    return (
        f"<section><h2>{count['wrong']} wrong, {count['ok'] + count['close']} right, {count['unchecked']} not checked</h2>"
        f'<p class="intro">Compared with the SEC filings of {esc(book.name.rstrip("."))}. Struck numbers are followed by the filed value.</p><p class="checked">{marked_text(text, verdicts)}</p></section>'
        f'<section><div class="scroll"><table class="verdicts"><thead><tr><th>Result</th><th>Text says</th><th>Filing says</th><th>Compared with</th></tr></thead><tbody>{rows}</tbody></table></div></section>'
    )


# --- charts -------------------------------------------------------------------


def _chart(facts: list[Fact], title: str, *, line: bool) -> str:
    """Small bar or line chart. Every value is also in the table below it."""
    if len(facts) < 3:
        return ""
    width, height, left = 260.0, 96.0, 4.0
    values = [f.value for f in facts]
    low, high = min(0.0, *values), max(0.0, *values)
    y = lambda v: height * (high - v) / ((high - low) or 1)  # noqa: E731 - local shorthand
    slot = (width - 2 * left) / len(facts)
    x = lambda i: left + slot * (i + 0.5)  # noqa: E731
    marks = [f'<line x1="0" x2="{width}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="var(--line)"/>']
    if line:
        path = " ".join(f"{'M' if i == 0 else 'L'}{x(i):.1f} {y(v):.1f}" for i, v in enumerate(values))
        marks.append(
            f'<path d="{path}" fill="none" stroke="var(--data)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
        )
        marks.append(
            f'<circle cx="{x(len(values) - 1):.1f}" cy="{y(values[-1]):.1f}" r="4" fill="var(--data)" stroke="var(--page)" stroke-width="2"/>'
        )
    else:
        thick = min(slot - 2, 24)
        for i, v in enumerate(values):
            top, bottom = min(y(v), y(0)), max(y(v), y(0))
            r, tall = min(4, (bottom - top) / 2, thick / 2), bottom - top
            a, b = x(i) - thick / 2, x(i) + thick / 2
            if v >= 0:
                d = f"M{a:.1f} {bottom:.1f}V{top + r:.1f}Q{a:.1f} {top:.1f} {a + r:.1f} {top:.1f}H{b - r:.1f}Q{b:.1f} {top:.1f} {b:.1f} {top + r:.1f}V{bottom:.1f}Z"
            else:
                d = f"M{a:.1f} {top:.1f}V{bottom - r:.1f}Q{a:.1f} {bottom:.1f} {a + r:.1f} {bottom:.1f}H{b - r:.1f}Q{b:.1f} {bottom:.1f} {b:.1f} {bottom - r:.1f}V{top:.1f}Z"
            if tall > 0.2:
                marks.append(f'<path d="{d}" fill="var(--data)"/>')
    for i, f in enumerate(facts):
        marks.append(
            f'<rect x="{left + slot * i:.1f}" y="0" width="{slot:.1f}" height="{height}" fill="transparent" tabindex="0" data-tip="{esc(f.period)}: {esc(f.text())}"/>'
        )
    labels = f'<text x="{x(0):.1f}" y="{height + 15}" text-anchor="start" dx="-8">{facts[0].period}</text><text x="{x(len(facts) - 1):.1f}" y="{height + 15}" text-anchor="end" dx="8">{facts[-1].period}</text>'
    return (
        f"<figure><figcaption><b>{esc(title)}</b>{_number(facts[-1])}</figcaption>"
        f'<svg viewBox="0 0 {width:.0f} {height + 20:.0f}" role="img" aria-label="{esc(title)}, {facts[0].period} to {facts[-1].period}">{"".join(marks)}{labels}</svg></figure>'
    )


def _history(report: Report) -> str:
    book = report.desk.book
    now = book.current == "TTM"

    def series(name: str) -> list[Fact]:
        return book.series(name) + ([book.fact(name)] if now and book.fact(name) else [])

    charts = "".join(
        _chart(series(name), title, line=line)
        for name, title, line in (
            ("revenue", "Revenue", False),
            ("free_cash_flow", "Free cash flow", False),
            ("operating_margin", "Operating margin", True),
            ("roic", "Return on capital", True),
        )
    )
    periods = [*book.years[-6:], *(["TTM"] if now else [])]
    rows = []
    for name, label in TABLE:
        cells = [book.fact(name, p) for p in periods]
        if any(cells):
            rows.append(f"<tr><td>{esc(label)}</td>{''.join(f'<td>{_number(c)}</td>' for c in cells)}</tr>")
    note = " TTM is the trailing twelve months." if now else ""
    return (
        f'<section><h2>The record</h2><p class="intro">Select any number to see its formula and the filing it came from.{note}</p><div class="charts">{charts}</div>'
        f'<div class="scroll"><table><thead><tr><th></th>{"".join(f"<th>{p}</th>" for p in periods)}</tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>'
    )


def _facts(report: Report) -> str:
    book = report.desk.book
    shown = [f for f in book.facts.values() if not f.id.startswith("_")]
    rows = "".join(
        f"<tr><td>{esc(f.id)}</td><td>{esc(f.label)}</td><td>{_number(f)}</td><td>{esc(f.source or '= ' + f.formula)}</td></tr>"
        for f in shown
    )
    return (
        f'<section><details><summary>All {len(shown)} facts behind this report</summary><input class="find" id="find" type="search" placeholder="Filter, for example: margin FY2025" aria-label="Filter facts">'
        f'<div class="scroll"><table class="all"><thead><tr><th>ID</th><th>Meaning</th><th>Value</th><th>SEC tag or formula</th></tr></thead><tbody>{rows}</tbody></table></div></details></section>'
    )
