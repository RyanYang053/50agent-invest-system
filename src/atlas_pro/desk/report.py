"""Run the desk for one company and write the result as text, Markdown or JSON.

``research()`` is the Python entry point::

    from atlas_pro.desk.report import research
    report = research("NVDA", sample=True, price=180)
    print(report.desk.valuation.values["base"])
"""

from __future__ import annotations

import sys
from dataclasses import asdict, dataclass
from datetime import date

from .agents import NEGATIVE, NEUTRAL, POSITIVE, Desk, quality, run_agents, summary_line, tally
from .facts import FactBook, build_book, format_value
from .llm import Panel
from .metrics import add_metrics
from .sources import SourceError, clean_ticker, fetch_quote, load_company
from .valuation import SCENARIOS, Price, position, value_company

DISCLAIMER = "Research and education only. Not investment advice, not a recommendation to buy or sell. Model values depend on assumptions you should check."
MARKS = {POSITIVE: "+", NEUTRAL: "~", NEGATIVE: "-"}
COUNCIL = ("A051", "A052", "A053", "A054", "A055")
ANALYSTS = ("A032", "A033", "A034", "A035", "A041", "A042")
TABLE = (
    ("revenue", "Revenue"), ("revenue_growth", "Growth"), ("gross_margin", "Gross margin"), ("operating_margin", "Operating margin"),
    ("net_income", "Net income"), ("net_margin", "Net margin"), ("free_cash_flow", "Free cash flow"), ("roic", "Return on capital"),
    ("roe", "Return on equity"), ("total_debt", "Total debt"),
    ("liquid_assets", "Cash and securities"),
)  # fmt: skip


@dataclass
class Report:
    desk: Desk
    origin: str
    asof: str
    panel: Panel | None = None

    @property
    def ticker(self) -> str:
        return self.desk.book.ticker


def research(
    ticker: str,
    *,
    sample: bool = False,
    price: float | None = None,
    price_source: str = "entered by you",
    quote: bool = False,
    asof: str | None = None,
    refresh: bool = False,
    wacc: float | None = None,
    growth: float | None = None,
    margin: float | None = None,
) -> Report:
    """Fetch, value and judge one company. Raises ``SourceError`` or ``UnsupportedCompany``."""
    ticker = clean_ticker(ticker)
    if price is not None and not 0 < price < 1e7:
        raise SourceError("The price must be a positive number.")
    data, origin = load_company(ticker, sample=sample, refresh=refresh)
    asof = asof or date.today().isoformat()
    book = add_metrics(build_book(data, ticker=ticker, cutoff=asof))
    if price is not None:
        quoted = Price(price, price_source)
        if price_source.startswith("example"):
            origin += f"; ${price:g} is an {price_source}"
    else:
        quoted = fetch_quote(ticker) if quote else None
    return Report(run_agents(book, value_company(book, quoted, wacc=wacc, growth=growth, margin=margin)), origin, asof)


def history_lines(book: FactBook) -> tuple[tuple[str, str, bool], ...]:
    """The four measures worth charting: fact, title, and whether it is a rate."""
    if book.financial:
        return (
            ("revenue", "Revenue", False),
            ("net_income", "Net income", False),
            ("net_margin", "Net margin", True),
            ("roe", "Return on equity", True),
        )
    return (
        ("revenue", "Revenue", False),
        ("free_cash_flow", "Free cash flow", False),
        ("operating_margin", "Operating margin", True),
        ("roic", "Return on capital", True),
    )


def price_story(desk: Desk) -> str:
    """The one-sentence version of the reverse DCF."""
    v, book = desk.valuation, desk.book
    if not v.ok:
        return v.withheld
    if not v.price:
        return f"The base case is worth {format_value(v.values['base'], 'USD/share')} a share. Add a price to see what growth the market is paying for."
    if v.implied_growth is None:
        return v.implied_note
    shown = format_value(v.price.value, "USD/share")
    past = book.fact("revenue_cagr_5y", "latest") or book.fact("revenue_cagr_3y", "latest")
    text = f"At {shown}, the market is paying for revenue growth of {v.implied_growth:.1%} a year for {v.shared['years']} years."
    return text + (
        f" The company grew {past.text()} a year over the last {past.label.split(', ')[-1]}." if past else ""
    )


# --- terminal -----------------------------------------------------------------


def _spark(values: list[float]) -> str:
    low, high = min(0.0, *values), max(values)
    return "".join("▁▂▃▄▅▆▇█"[round(7 * (v - low) / (high - low))] if high > low else "▁" for v in values)


def _painter(color: bool):
    codes = {"bold": "1", "dim": "2", POSITIVE: "32", NEGATIVE: "31", NEUTRAL: "33", "accent": "36"}
    return (lambda text, style: f"\x1b[{codes[style]}m{text}\x1b[0m") if color else (lambda text, style: text)


def _wrap(text: str, width: int, indent: str) -> str:
    import textwrap

    return textwrap.fill(text, width, initial_indent=indent, subsequent_indent=indent)


def render_text(report: Report, *, color: bool = False, width: int = 100) -> str:
    desk, paint = report.desk, _painter(color)
    book, v = desk.book, desk.valuation
    newest = desk.fact("revenue") or desk.fact("net_income")
    out = [
        "",
        f"{paint(book.name, 'bold')} ({book.ticker})   figures to {newest.end}   {paint(report.origin, 'dim')}",
        "",
    ]
    out += [f"  {paint(summary_line(desk), 'bold')}", _wrap(price_story(desk), width, "  "), ""]
    if v.ok:
        cells = [f"{k} {format_value(v.values[k], 'USD/share')}" for k in SCENARIOS]
        priced = (
            f"price {desk.text('price', 'latest')} ({v.price.source}{', ' + v.price.asof if v.price.asof else ''})   "
            if v.price
            else ""
        )
        out += [f"  {paint('VALUE PER SHARE', 'accent')}   {priced}{'   '.join(cells)}", ""]
        if v.caution:
            out += [_wrap(f"Caution: {v.caution}", width, "  "), ""]
    out.append(f"  {paint('TEN YEARS', 'accent')}")
    for name, label, _ in history_lines(book):
        facts = book.series(name) + ([book.fact(name)] if book.current == "TTM" and book.fact(name) else [])
        if len(facts) >= 2:
            out.append(
                f"    {label:<18}{_spark([f.value for f in facts]):<12} {facts[0].text():>9} ({facts[0].period}) -> {facts[-1].text()} ({facts[-1].period})"
            )
    for title, ids in (("ANALYSTS", ANALYSTS), ("INVESTOR COUNCIL", COUNCIL)):
        out += ["", f"  {paint(title, 'accent')}"]
        for agent_id in ids:
            finding = desk.findings[agent_id]
            if finding.status != "done":
                continue
            mark = paint(MARKS[finding.stance], finding.stance) if finding.stance else " "
            out.append(f"  {mark} {paint(finding.role, 'bold')}")
            out.append(_wrap(finding.headline, width, "      "))
    bear = desk.findings["A101"]
    if bear.status == "done":
        out += ["", f"  {paint('RED TEAM', 'accent')}", _wrap(bear.headline, width, "      ")]
    if report.panel:
        out += _panel_text(report.panel, paint, width)
    votes, states = tally(desk), _states(desk)
    out += [
        "",
        f"  50 agents: {states['done']} concluded, {states['refused']} refused by design, {states['input']} need data you did not give, {states['model']} need a model.",
        f"  Votes: {paint(str(votes[POSITIVE]) + ' positive', POSITIVE)}, {votes[NEUTRAL]} neutral, {paint(str(votes[NEGATIVE]) + ' negative', NEGATIVE)}.",
    ]
    if book.gaps:
        out += [_wrap("Data gaps: " + " ".join(book.gaps), width, "  ")]
    return "\n".join([*out, "", paint(_wrap(DISCLAIMER, width, "  "), "dim"), ""])


def _panel_text(panel: Panel, paint, width: int) -> list[str]:
    out = [
        "",
        f"  {paint('MODEL MEMOS', 'accent')}   {panel.model}   {panel.kept} claims kept, {panel.struck} struck by the fact checker",
    ]
    for memo in panel.memos:
        out.append(f"    {paint(memo.role, 'bold')}")
        if memo.error:
            out.append(_wrap(f"No memo: {memo.error}", width, "      "))
        if memo.headline:
            out.append(_wrap(memo.headline, width, "      "))
        out += [_wrap(f"* {c.text} [{', '.join(c.evidence)}]", width, "      ") for c in memo.claims]
        out += [paint(_wrap(f"x STRUCK: {s.text} ({s.reason})", width, "      "), NEGATIVE) for s in memo.struck]
    return out


def _states(desk: Desk) -> dict[str, int]:
    states = {"done": 0, "model": 0, "input": 0, "refused": 0}
    for finding in desk.findings.values():
        states[finding.status] += 1
    return states


# --- Markdown and JSON --------------------------------------------------------


def render_markdown(report: Report) -> str:
    desk = report.desk
    book, v = desk.book, desk.valuation
    link = lambda fact_id: _cite(book, fact_id)  # noqa: E731 - local shorthand
    out = [f"# {book.name} ({book.ticker})", "", f"**{summary_line(desk)}** {price_story(desk)}", ""]
    if v.ok:
        out += ["| Case | First-year growth | Long-run margin | Value per share |", "| --- | ---: | ---: | ---: |"]
        out += [
            f"| {k} | {v.drivers[k]['first_year_growth']:.1%} | {v.drivers[k]['final_margin']:.1%} | {format_value(v.values[k], 'USD/share')} |"
            for k in SCENARIOS
        ]
        out += [
            "",
            f"Cost of capital {v.shared['wacc']:.1%}, tax {v.shared['tax']:.1%}, {v.shared['years']} forecast years.",
            "",
        ]
        if v.caution:
            out += [f"**Caution:** {v.caution}", ""]
    periods = [*book.years[-5:], *(["TTM"] if book.current == "TTM" else [])]
    out += ["## Financials", "", f"| | {' | '.join(periods)} |", f"| --- |{' ---: |' * len(periods)}"]
    for name, label in TABLE:
        cells = [f.text() if (f := book.fact(name, p)) else "" for p in periods]
        if any(cells):
            out.append(f"| {label} | {' | '.join(cells)} |")
    if report.panel:
        out += [
            "",
            f"## Model memos ({report.panel.model})",
            "",
            f"{report.panel.kept} claims kept, {report.panel.struck} struck by the fact checker.",
        ]
        for memo in report.panel.memos:
            out += ["", f"### {memo.role}", "", memo.headline or (f"No memo: {memo.error}" if memo.error else "")]
            out += [f"- {c.text} {' '.join(link(e) for e in c.evidence)}" for c in memo.claims]
            out += [f"- ~~{s.text}~~ (struck: {s.reason})" for s in memo.struck]
    out += ["", "## All 50 agents", "", "| Agent | Vote | Finding |", "| --- | --- | --- |"]
    out += [f"| {f.agent_id} {f.role} | {f.stance or f.status} | {f.headline} |" for f in desk.findings.values()]
    out += ["", f"Source: {report.origin}, as known on {report.asof}. {DISCLAIMER}", ""]
    return "\n".join(out)


def _cite(book, fact_id: str) -> str:
    fact = book.facts.get(fact_id)
    return f"[`{fact_id}`]({book.filing_url(fact.accession)})" if fact and fact.accession else f"`{fact_id}`"


def to_dict(report: Report) -> dict:
    """Everything in the report as plain data. ``can_trade`` is always false."""
    desk = report.desk
    book, v = desk.book, desk.valuation
    grade, passed, known = quality(desk)
    return {
        "company": {"name": book.name, "ticker": book.ticker, "cik": book.cik},
        "asof": report.asof,
        "origin": report.origin,
        "current_period": book.current,
        "summary": summary_line(desk),
        "price_story": price_story(desk),
        "business_quality": {"grade": grade, "passed": passed, "known": known},
        "price_position": position(v),
        "votes": tally(desk),
        "agent_states": _states(desk),
        "valuation": asdict(v),
        "findings": [asdict(f) for f in desk.findings.values()],
        "panel": None if report.panel is None else {**asdict(report.panel), "claims_kept": report.panel.kept, "claims_struck": report.panel.struck},
        "facts": {
            f.id: {
                "label": f.label, "value": f.value, "text": f.text(), "unit": f.unit, "period": f.period, "end": f.end,
                **({"tag": f.source, "form": f.form, "filed": f.filed, "url": book.filing_url(f.accession)} if f.accession else {}),
                **({"formula": f.formula, "inputs": list(f.inputs)} if f.formula else {}),
                **({"note": f.note} if f.note else {}),
            }
            for f in book.facts.values()
            if not f.id.startswith("_")
        },
        "gaps": book.gaps,
        "can_trade": False,
        "disclaimer": DISCLAIMER,
    }  # fmt: skip


def use_color(stream=sys.stdout) -> bool:
    import os

    return stream.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
