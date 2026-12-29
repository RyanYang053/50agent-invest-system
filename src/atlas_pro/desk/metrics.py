"""Ratios, growth rates and forensic scores, each stored as a derived fact.

Formulas follow the published originals:

* Piotroski (2000), nine-signal F-score.
* Altman, Hartzell and Peck (1995), Z''-score for non-manufacturers, which needs
  no share price. Above 2.6 is the safe zone, below 1.1 the distress zone.
* Beneish (1999), eight-variable M-score. Above -1.78 is the warning zone.
"""

from __future__ import annotations

from .facts import Fact, FactBook


def _ratio(
    book: FactBook, name: str, label: str, top: str, bottom: str, period: str, *, unit: str = "ratio", formula: str = ""
) -> Fact | None:
    a, b = book.fact(top, period), book.fact(bottom, period)
    if a is None or b is None or b.value <= 0:
        return None
    text = formula or f"{a.label.lower()} / {b.label.lower()}"
    return book.derive(name, label, a.value / b.value, unit, period, text, (a, b))


def tax_rate(book: FactBook, period: str) -> float | None:
    """Effective rate, or None when there is no positive pre-tax income to measure it on."""
    pretax, tax = book.value("pretax_income", period), book.value("income_tax", period)
    if pretax is None or tax is None or pretax <= 0:
        return None
    return min(max(tax / pretax, 0.0), 0.5)


def add_metrics(book: FactBook) -> FactBook:
    periods = [*book.years, *(["TTM"] if book.current == "TTM" else [])]
    if book.financial:
        return _add_financial_metrics(book, periods)
    for period in periods:
        _ratio(book, "gross_margin", "Gross margin", "gross_profit", "revenue", period)
        _ratio(book, "operating_margin", "Operating margin", "operating_income", "revenue", period)
        _ratio(book, "net_margin", "Net margin", "net_income", "revenue", period)
        _ratio(book, "fcf_margin", "Free cash flow margin", "free_cash_flow", "revenue", period)
        _ratio(book, "capex_intensity", "Capex intensity", "capex", "revenue", period)
        _ratio(book, "sbc_ratio", "Stock compensation / revenue", "stock_compensation", "revenue", period)
        _ratio(book, "cash_conversion", "Cash conversion", "operating_cash_flow", "net_income", period, unit="x")
        _ratio(book, "current_ratio", "Current ratio", "current_assets", "current_liabilities", period, unit="x")
        _ratio(book, "debt_to_equity", "Debt / equity", "total_debt", "equity", period, unit="x")
        _ratio(book, "roe", "Return on equity", "net_income", "equity", period)
        _coverage(book, period)
        _roic(book, period)
        _accruals(book, period)
    _growth(book)
    _compound(book)
    _averages(book)
    _share_change(book)
    if len(book.years) >= 2 and book.years_apart(*book.years[-2:]) == 1:
        _piotroski(book, book.years[-2], book.years[-1])
        _beneish(book, book.years[-2], book.years[-1])
    _altman(book, book.years[-1])
    return book


def _add_financial_metrics(book: FactBook, periods: list[str]) -> FactBook:
    """Margins on capital, cash-flow and distress scores mislead for lenders and insurers, so they are left out."""
    for period in periods:
        _ratio(book, "net_margin", "Net margin", "net_income", "revenue", period)
        _ratio(book, "roe", "Return on equity", "net_income", "equity", period)
    _growth(book)
    _compound(book)
    _share_change(book)
    return book


def _growth(book: FactBook) -> None:
    for before, year in zip(book.years, book.years[1:], strict=False):
        old, new = book.fact("revenue", before), book.fact("revenue", year)
        if old and new and old.value > 0 and book.years_apart(before, year) == 1:
            book.derive(
                "revenue_growth",
                "Revenue growth",
                new.value / old.value - 1,
                "ratio",
                year,
                f"revenue {year} / revenue {before} - 1",
                (new, old),
            )


def _coverage(book: FactBook, period: str) -> None:
    profit, interest = book.fact("operating_income", period), book.fact("interest_expense", period)
    if profit and interest and interest.value > 0:
        book.derive(
            "interest_coverage",
            "Interest coverage",
            profit.value / interest.value,
            "x",
            period,
            "operating income / interest expense",
            (profit, interest),
        )


def _roic(book: FactBook, period: str) -> None:
    profit, equity, debt = (book.fact(k, period) for k in ("operating_income", "equity", "total_debt"))
    if not profit or not equity or not debt or equity.value + debt.value <= 0:
        return
    rate = tax_rate(book, period)
    rate = 0.21 if rate is None else rate
    after_tax = profit.value - max(profit.value, 0) * rate
    book.derive(
        "roic",
        "Return on capital",
        after_tax / (equity.value + debt.value),
        "ratio",
        period,
        f"operating income after {rate:.0%} tax / (equity + debt)",
        (profit, equity, debt),
    )


def _accruals(book: FactBook, period: str) -> None:
    income, cash, assets = (book.fact(k, period) for k in ("net_income", "operating_cash_flow", "assets"))
    if income and cash and assets and assets.value > 0:
        book.derive(
            "accruals",
            "Accruals / assets",
            (income.value - cash.value) / assets.value,
            "ratio",
            period,
            "(net income - operating cash flow) / total assets",
            (income, cash, assets),
        )


def _compound(book: FactBook) -> None:
    """Growth per year over 3, 5 and up to 9 fiscal years."""
    history = book.series("revenue")
    for span in (3, 5, 9):
        if len(history) <= span:
            continue
        first, last = history[-1 - span], history[-1]
        if first.value > 0 and last.value > 0 and book.years_apart(first.period, last.period) == span:
            rate = (last.value / first.value) ** (1 / span) - 1
            book.derive(
                f"revenue_cagr_{span}y",
                f"Revenue growth per year, {span} years",
                rate,
                "ratio",
                "latest",
                f"(revenue {last.period} / revenue {first.period})^(1/{span}) - 1",
                (last, first),
            )


def _averages(book: FactBook) -> None:
    for name in ("gross_margin", "operating_margin", "roic", "fcf_margin"):
        values = book.series(name, 5)
        if len(values) >= 3:
            label = f"{values[-1].label}, {len(values)}-year average"
            book.derive(
                f"{name}_avg",
                label,
                sum(v.value for v in values) / len(values),
                "ratio",
                "latest",
                f"mean of {values[0].period} to {values[-1].period}",
                values,
            )
            spread = max(v.value for v in values) - min(v.value for v in values)
            book.derive(
                f"{name}_range",
                f"{values[-1].label}, {len(values)}-year range",
                spread,
                "ratio",
                "latest",
                "highest year - lowest year",
                values,
            )


def _share_change(book: FactBook) -> None:
    """Only the years restated together in the newest 10-K, so splits cannot distort it."""
    values = [
        f
        for f in book.series("diluted_shares")
        if f.accession == getattr(book.fact("diluted_shares", book.years[-1]), "accession", None)
    ]
    if len(values) >= 2:
        first, last = values[0], values[-1]
        years = len(values) - 1
        book.derive(
            "share_change",
            f"Diluted share count change over {years} years",
            last.value / first.value - 1,
            "ratio",
            "latest",
            f"shares {last.period} / shares {first.period} - 1",
            (last, first),
        )


def _piotroski(book: FactBook, before: str, year: str) -> None:
    """Nine yes/no signals. A signal whose inputs are missing is skipped and lowers the maximum."""
    v = book.value

    def ratio(top: str, bottom: str, period: str) -> float | None:
        a, b = v(top, period), v(bottom, period)
        return None if a is None or not b else a / b

    def better(now: float | None, then: float | None, *, lower: bool = False) -> bool | None:
        if now is None or then is None:
            return None
        return now < then if lower else now > then

    income, cash = v("net_income", year), v("operating_cash_flow", year)
    shares_now, shares_then = v("diluted_shares", year), v("diluted_shares", before)
    signals = {
        "profitable": None if income is None else income > 0,
        "cash generative": None if cash is None else cash > 0,
        "return on assets up": better(ratio("net_income", "assets", year), ratio("net_income", "assets", before)),
        "cash flow above profit": None if income is None or cash is None else cash > income,
        "leverage down": _leverage_down(ratio("total_debt", "assets", year), ratio("total_debt", "assets", before)),
        "liquidity up": better(
            ratio("current_assets", "current_liabilities", year), ratio("current_assets", "current_liabilities", before)
        ),
        "no new shares": None if not shares_now or not shares_then else shares_now <= shares_then * 1.001,
        "gross margin up": better(v("gross_margin", year), v("gross_margin", before)),
        "asset turnover up": better(ratio("revenue", "assets", year), ratio("revenue", "assets", before)),
    }
    known = {k: s for k, s in signals.items() if s is not None}
    if len(known) < 7:
        return
    failed = [k for k, s in known.items() if not s]
    note = "Not met: " + ", ".join(failed) + "." if failed else "All signals met."
    if len(known) < 9:
        note += f" {9 - len(known)} signal(s) could not be computed."
    inputs = [
        f"{k}.{p}"
        for k in ("net_income", "operating_cash_flow", "assets", "total_debt", "diluted_shares", "gross_margin")
        for p in (year, before)
        if f"{k}.{p}" in book.facts
    ]
    book.derive(
        "piotroski",
        f"Piotroski F-score (out of {len(known)})",
        sum(known.values()),
        "score",
        year,
        "count of nine year-over-year health signals",
        inputs,
        note,
    )


def _leverage_down(now: float | None, then: float | None) -> bool | None:
    if now is None or then is None:
        return None
    return now <= then


def _altman(book: FactBook, year: str) -> None:
    names = (
        "current_assets",
        "current_liabilities",
        "retained_earnings",
        "operating_income",
        "equity",
        "liabilities",
        "assets",
    )
    found = [book.fact(n, year) for n in names]
    if any(f is None for f in found) or found[5].value <= 0 or found[6].value <= 0:
        return
    ca, cl, retained, profit, equity, liabilities, assets = (f.value for f in found)
    score = 6.56 * (ca - cl) / assets + 3.26 * retained / assets + 6.72 * profit / assets + 1.05 * equity / liabilities
    zone = "safe zone" if score > 2.6 else "distress zone" if score < 1.1 else "grey zone"
    book.derive(
        "altman_z",
        "Altman Z''-score",
        score,
        "score",
        year,
        "6.56 WC/TA + 3.26 RE/TA + 6.72 EBIT/TA + 1.05 equity/liabilities",
        found,
        zone,
    )


def _beneish(book: FactBook, before: str, year: str) -> None:
    names = (
        "receivables",
        "revenue",
        "gross_margin",
        "current_assets",
        "ppe",
        "assets",
        "depreciation",
        "sga",
        "net_income",
        "operating_cash_flow",
        "current_liabilities",
        "total_debt",
    )
    now, then = ({n: book.value(n, p) for n in names} for p in (year, before))
    if any(x is None for x in (*now.values(), *then.values())):
        return
    if (
        min(
            now["revenue"],
            then["revenue"],
            then["receivables"],
            now["gross_margin"],
            then["sga"],
            now["assets"],
            then["assets"],
        )
        <= 0
    ):
        return
    soft = lambda d: 1 - (d["current_assets"] + d["ppe"]) / d["assets"]  # noqa: E731
    wear = lambda d: d["depreciation"] / (d["depreciation"] + d["ppe"])  # noqa: E731
    debt = lambda d: (d["current_liabilities"] + d["total_debt"]) / d["assets"]  # noqa: E731
    if soft(then) <= 0 or wear(now) <= 0 or debt(then) <= 0:
        return
    score = (
        -4.84
        + 0.920 * (now["receivables"] / now["revenue"]) / (then["receivables"] / then["revenue"])
        + 0.528 * then["gross_margin"] / now["gross_margin"]
        + 0.404 * soft(now) / soft(then)
        + 0.892 * now["revenue"] / then["revenue"]
        + 0.115 * wear(then) / wear(now)
        - 0.172 * (now["sga"] / now["revenue"]) / (then["sga"] / then["revenue"])
        + 4.679 * (now["net_income"] - now["operating_cash_flow"]) / now["assets"]
        - 0.327 * debt(now) / debt(then)
    )
    note = (
        "Above -1.78: resembles past earnings manipulators. Fast growth alone can cause this."
        if score > -1.78
        else "Below -1.78: no manipulation pattern."
    )
    book.derive(
        "beneish_m",
        "Beneish M-score",
        score,
        "score",
        year,
        "eight-variable earnings manipulation model",
        [f"{n}.{p}" for n in names for p in (year, before)],
        note,
    )
