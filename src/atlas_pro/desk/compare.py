"""Put several companies side by side on the same measures."""

from __future__ import annotations

from .agents import quality, tally
from .facts import UnsupportedCompany, format_value
from .report import Report, research
from .sources import SourceError
from .valuation import position

ROWS = (
    ("Revenue", "revenue"), ("Growth now", "revenue_growth"), ("Growth a year, 5 years", "revenue_cagr_5y"), ("Gross margin", "gross_margin"),
    ("Operating margin", "operating_margin"), ("Return on capital", "roic"), ("Free cash flow margin", "fcf_margin"), ("Net debt", "net_debt"),
    ("Share count change", "share_change"), ("Piotroski F-score", "piotroski"), ("Price / earnings", "pe"), ("Free cash flow yield", "fcf_yield"),
    ("Growth the price implies", "implied_growth"),
)  # fmt: skip


def compare(companies: list[tuple[str, float | None]], *, sample: bool = False, quote: bool = False) -> list[Report]:
    """Research each (ticker, price). One bad ticker fails the whole comparison with its name."""
    if not 2 <= len(companies) <= 8:
        raise SourceError("Compare two to eight companies.")
    reports = []
    for ticker, price in companies:
        try:
            reports.append(research(ticker, sample=sample, price=price, quote=quote and price is None))
        except (SourceError, UnsupportedCompany) as error:
            raise SourceError(f"{ticker}: {error}") from None
    return reports


def table(reports: list[Report]) -> list[tuple[str, list[str]]]:
    rows = [("Figures to", [(r.desk.fact("revenue") or r.desk.fact("net_income")).end for r in reports])]
    for label, name in ROWS:
        cells = [r.desk.text(name) for r in reports]
        if any(c != "n/a" for c in cells):
            rows.append((label, cells))
    grades = [quality(r.desk) for r in reports]
    rows.append(("Business", [f"{g.lower()} ({p}/{k})" for g, p, k in grades]))
    rows.append(("Base value", [format_value(r.desk.valuation.values.get("base"), "USD/share") for r in reports]))
    if any(r.desk.valuation.price for r in reports):
        rows.append(("Price", [r.desk.text("price", "latest") for r in reports]))
        rows.append(("Price is", [position(r.desk.valuation).lower() for r in reports]))
    votes = [tally(r.desk) for r in reports]
    rows.append(("Votes + / = / -", [f"{v['positive']} / {v['neutral']} / {v['negative']}" for v in votes]))
    return rows


def render_compare(reports: list[Report], *, markdown: bool = False) -> str:
    head, rows = [r.ticker for r in reports], table(reports)
    if markdown:
        return "\n".join(
            [
                f"| | {' | '.join(head)} |",
                f"| --- |{' ---: |' * len(head)}",
                *(f"| {label} | {' | '.join(cells)} |" for label, cells in rows),
            ]
        )
    first = max(len(label) for label, _ in rows)
    widths = [max(len(head[i]), *(len(cells[i]) for _, cells in rows)) for i in range(len(head))]
    lines = [" " * first + "  " + "  ".join(h.rjust(w) for h, w in zip(head, widths, strict=True))]
    lines += [
        label.ljust(first) + "  " + "  ".join(c.rjust(w) for c, w in zip(cells, widths, strict=True))
        for label, cells in rows
    ]
    return "\n".join(lines)
