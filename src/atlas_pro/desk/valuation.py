"""Scenario DCF and "what must be true" reverse DCF, with every assumption visible.

The cash-flow maths is :func:`atlas_pro.research.dcf`, the same tested engine the
rest of Atlas uses. This module only turns company history into assumptions. They
are mechanical starting points, not forecasts, and each one can be overridden.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median

from ..research import dcf, reverse_dcf
from .facts import Fact, FactBook, format_value
from .metrics import tax_rate

YEARS = 10
CAPEX_YEARS = 5  # a build-out is assumed to normalise in five years, not ten
SCENARIOS = ("bear", "base", "bull")


@dataclass(frozen=True)
class Price:
    """A share price and where it came from."""

    value: float
    source: str
    asof: str = ""


@dataclass
class Valuation:
    price: Price | None = None
    withheld: str = ""  # reason there is no DCF, empty when there is one
    caution: str = ""  # why this DCF deserves extra doubt
    drivers: dict = field(default_factory=dict)  # scenario -> growth, margin, terminal growth
    shared: dict = field(default_factory=dict)  # assumptions common to all scenarios
    values: dict = field(default_factory=dict)  # scenario -> value per share
    base: dict = field(default_factory=dict)  # full DCF output for the base case
    implied_growth: float | None = None
    implied_note: str = ""
    sensitivity: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.withheld


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _fade(start: float, end: float, years: int = YEARS) -> list[float]:
    """Straight line from ``start`` in year 1 to ``end`` in the final year."""
    return [start + (end - start) * i / (years - 1) for i in range(years)]


def _starting_growth(book: FactBook) -> tuple[float, list[Fact]]:
    facts = [
        book.fact("revenue_growth") or book.fact("revenue_growth", book.years[-1]),
        book.fact("revenue_cagr_3y", "latest"),
        book.fact("revenue_cagr_5y", "latest"),
    ]
    known = [f for f in facts if f]
    return (_clip(median(f.value for f in known), -0.05, 0.35), known) if known else (0.03, [])


def value_company(
    book: FactBook,
    price: Price | None = None,
    *,
    wacc: float | None = None,
    growth: float | None = None,
    margin: float | None = None,
) -> Valuation:
    """Value a company three ways. Overrides replace the base case and shift the other two."""
    result = Valuation(price=price)
    if price:
        _add_price_facts(book, price)
    if book.financial:
        result.withheld = "Banks, insurers and property companies need a different model: debt and interest are their raw material, not their financing."
        return result
    needed = {k: book.fact(k) for k in ("revenue", "operating_margin", "net_debt")}
    shares = book.fact("valuation_shares", "latest")
    missing = [k.replace("_", " ") for k, f in needed.items() if f is None] + ([] if shares else ["share count"])
    if missing:
        result.withheld = f"Missing from the filings: {', '.join(missing)}."
        return result
    if needed["revenue"].value <= 0:
        result.withheld = "The company reports no revenue."
        return result

    now = needed["operating_margin"].value
    average = book.fact("operating_margin_avg", "latest")
    normal = average.value if average else now
    if margin is None and now <= 0 and normal <= 0.02:
        result.withheld = "The company loses money on operations, so a DCF would rest entirely on a guessed future margin. Pass --margin to supply one."
        return result
    target = _clip((now + normal) / 2, 0.02, 0.70) if margin is None else margin
    start, growth_facts = _starting_growth(book)
    start = start if growth is None else growth
    spread = max(0.03, 0.4 * abs(start))

    coverage = book.value("interest_coverage")
    fragile = (coverage is not None and coverage < 4) or book.value("operating_income") < 1e9
    rate = wacc if wacc is not None else (0.10 if fragile else 0.09)
    rates = [r for y in book.years[-3:] if (r := tax_rate(book, y)) is not None]
    tax = _clip(median(rates), 0.10, 0.30) if rates else 0.21

    revenue = needed["revenue"].value
    depreciation = _clip((book.value("depreciation") or 0.0) / revenue, 0.0, 0.5)
    capex = _clip((book.value("capex") or 0.0) / revenue, 0.0, 0.8)
    plant = _clip((book.value("ppe") or 0.0) / revenue, 0.0, 5.0)
    working = sum(book.value(k) or 0.0 for k in ("receivables", "inventory")) - (book.value("payables") or 0.0)
    working = _clip(working / revenue, 0.0, 0.30)

    def assumptions(kind: str) -> dict:
        shift = {"bear": -1, "base": 0, "bull": 1}[kind]
        final_growth = 0.025 + 0.005 * shift
        final_margin = {
            "bear": min(target, normal if normal > 0 else target) * 0.8,
            "base": target,
            "bull": max(target, now, normal) if margin is None else target * 1.15,
        }[kind]
        # Long-run capex replaces wear and grows the asset base in line with sales.
        final_capex = _clip(depreciation + final_growth * plant, 0.0, 0.8)
        return {
            "revenue": revenue / 1e6,
            "growth": _fade(_clip(start + shift * spread, min(-0.15, start), max(0.60, start)), final_growth),
            "margin": _fade(
                max(now, -0.95) if margin is None else (now + target) / 2 if now > 0 else target / YEARS, final_margin
            ),
            "tax": tax,
            "da_rate": [depreciation] * YEARS,
            "capex_rate": _fade(capex, final_capex, CAPEX_YEARS) + [final_capex] * (YEARS - CAPEX_YEARS),
            "nwc_rate": [working] * YEARS,
            "wacc": rate,
            "terminal_growth": final_growth,
            "net_debt": needed["net_debt"].value / 1e6,
            "diluted_shares": shares.value / 1e6,
        }

    try:
        plans = {kind: assumptions(kind) for kind in SCENARIOS}
        runs = {kind: dcf(**plans[kind]) for kind in SCENARIOS}
    except ValueError as error:
        result.withheld = f"The cash flows do not support a DCF ({error})."
        return result

    result.values = {kind: runs[kind]["value_per_share"] for kind in SCENARIOS}
    result.base = runs["base"]
    result.drivers = {
        kind: {
            "first_year_growth": p["growth"][0],
            "final_margin": p["margin"][-1],
            "terminal_growth": p["terminal_growth"],
        }
        for kind, p in plans.items()
    }
    base = plans["base"]
    result.shared = {
        "wacc": rate,
        "tax": tax,
        "years": YEARS,
        "capex_years": CAPEX_YEARS,
        "revenue": base["revenue"],
        "first_year_margin": base["margin"][0],
        "da_rate": depreciation,
        "capex_first": base["capex_rate"][0],
        "capex_final": base["capex_rate"][-1],
        "plant": plant,
        "nwc_rate": working,
        "net_debt": base["net_debt"],
        "diluted_shares": base["diluted_shares"],
        "growth_evidence": [f.id for f in growth_facts],
        "overridden": [n for n, v in (("wacc", wacc), ("growth", growth), ("margin", margin)) if v is not None],
    }
    for name, label, value in (
        ("assumed_wacc", "Assumed cost of capital", rate),
        ("assumed_growth", "Assumed first-year growth, base case", base["growth"][0]),
        ("assumed_margin", "Assumed long-run operating margin, base case", base["margin"][-1]),
        ("assumed_terminal_growth", "Assumed growth after year 10, base case", base["terminal_growth"]),
        ("terminal_value_share", "Share of value beyond year 10, base case", result.base["terminal_value_share"]),
    ):
        book.derive(
            name,
            label,
            value,
            "ratio",
            "latest",
            "model assumption" if name.startswith("assumed") else "terminal value / enterprise value",
            (),
        )
    if capex > 0.25 and capex > 2 * base["capex_rate"][-1]:
        result.caution = (
            f"Capital spending is {capex:.0%} of revenue, far above the {base['capex_rate'][-1]:.0%} the model settles at. "
            "The value depends heavily on how soon that spending falls and what growth it buys."
        )
    result.sensitivity = _sensitivity(base)
    for kind in SCENARIOS:
        book.derive(
            f"value_{kind}",
            f"DCF value per share, {kind} case",
            result.values[kind],
            "USD/share",
            "latest",
            "10-year FCFF DCF",
            (needed["revenue"], needed["operating_margin"], needed["net_debt"], shares),
        )
    if result.price:
        _reverse(book, result, base)
    return result


def _sensitivity(base: dict) -> dict:
    offsets = {"wacc": (-0.01, -0.005, 0.0, 0.005, 0.01), "margin": (-0.05, -0.025, 0.0, 0.025, 0.05)}
    grid = []
    for step in offsets["wacc"]:
        row = []
        for change in offsets["margin"]:
            first, last = base["margin"][0], base["margin"][-1] + change
            try:
                row.append(
                    dcf(**(base | {"wacc": base["wacc"] + step, "margin": _fade(first, last)}))["value_per_share"]
                )
            except ValueError:
                row.append(None)
        grid.append(row)
    return {
        "wacc": [base["wacc"] + s for s in offsets["wacc"]],
        "margin": [base["margin"][-1] + c for c in offsets["margin"]],
        "values": grid,
    }


def _add_price_facts(book: FactBook, price: Price) -> None:
    where = f" ({price.asof})" if price.asof else ""
    book.derive("price", "Share price", price.value, "USD/share", "latest", price.source + where, ())
    shares = book.fact("valuation_shares", "latest")
    if not shares:
        return
    book.derive(
        "market_cap",
        "Market value",
        price.value * shares.value,
        "USD",
        "latest",
        "price x shares",
        ("price.latest", shares),
    )
    cash_flow = book.fact("free_cash_flow")
    if cash_flow:
        book.derive(
            "fcf_yield",
            "Free cash flow yield",
            cash_flow.value / (price.value * shares.value),
            "ratio",
            "latest",
            "free cash flow / market value",
            (cash_flow, "market_cap.latest"),
        )
    income = book.fact("net_income")
    if income and income.value > 0:
        book.derive(
            "pe",
            "Price / earnings",
            price.value * shares.value / income.value,
            "x",
            "latest",
            "market value / net income",
            ("market_cap.latest", income),
        )


def _reverse(book: FactBook, result: Valuation, base: dict) -> None:
    """Which constant 10-year growth rate makes the base case equal today's price?"""
    price = result.price
    try:
        solved = reverse_dcf(price.value, base, low=-0.3, high=1.0)
    except ValueError:
        solved = {"status": "UNSOLVED", "implied_growth": None}
    if solved["implied_growth"] is None:
        cheap = dcf(**(base | {"growth": [-0.3] * YEARS}))["value_per_share"] if _solves(base, -0.3) else None
        if cheap is not None and cheap > price.value:
            result.implied_note = "The price is below the model value even if sales shrank 30% a year. Check the inputs before believing that."
        else:
            result.implied_note = f"No growth rate up to 100% a year for {YEARS} years explains {format_value(price.value, 'USD/share')} at a {base['margin'][-1]:.0%} long-run margin."
        return
    result.implied_growth = solved["implied_growth"]
    book.derive(
        "implied_growth",
        f"Growth per year the price implies, {YEARS} years",
        result.implied_growth,
        "ratio",
        "latest",
        "reverse DCF on base-case margins",
        ("price.latest", "value_base.latest"),
    )


def _solves(base: dict, rate: float) -> bool:
    try:
        dcf(**(base | {"growth": [rate] * YEARS}))
    except ValueError:
        return False
    return True


def position(valuation: Valuation) -> str:
    """Where the price sits against the three cases. A description, not advice."""
    if not valuation.ok:
        return "NO VALUATION"
    if not valuation.price:
        return "ADD A PRICE"
    price, values = valuation.price.value, valuation.values
    low, high = min(values.values()), max(values.values())
    base = values["base"]
    if price < low:
        return "BELOW THE BEAR CASE"
    if price > high:
        return "ABOVE THE BULL CASE"
    if price < base * 0.8:
        return "BELOW BASE VALUE"
    if price > base * 1.2:
        return "ABOVE BASE VALUE"
    return "NEAR BASE VALUE"
