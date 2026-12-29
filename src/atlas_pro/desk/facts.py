"""Turn an SEC ``companyfacts`` response into a small, citable book of facts.

Every number the desk uses is a :class:`Fact` with a readable ID such as
``revenue.FY2025``, so reports, models and the fact checker can all point at the
same thing. Reported facts link to the filing they came from. Derived facts
carry their formula and the IDs of their inputs.

Missing data stays missing: nothing is filled with zero except debt, which is
zero only when a company reports no debt tag at all, and the fact says so.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

ANNUAL_FORMS = ("10-K", "10-K/A", "10-KT")
QUARTER_FORMS = ("10-Q", "10-Q/A")

# field -> (label, tags in order of preference)
FLOWS: dict[str, tuple[str, tuple[str, ...]]] = {
    # Order matters: Mastercard's contract revenue is gross of rebates, its "Revenues" is net.
    "revenue": (
        "Revenue",
        (
            "Revenues",
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "SalesRevenueNet",
        ),
    ),
    "cost_of_revenue": ("Cost of revenue", ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold")),
    "gross_profit": ("Gross profit", ("GrossProfit",)),
    "operating_income": ("Operating income", ("OperatingIncomeLoss",)),
    "pretax_income": (
        "Pre-tax income",
        (
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        ),
    ),
    "income_tax": ("Income tax", ("IncomeTaxExpenseBenefit",)),
    "net_income": ("Net income", ("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss")),
    "interest_expense": (
        "Interest expense",
        ("InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestAndDebtExpense"),
    ),
    "research_development": ("R&D expense", ("ResearchAndDevelopmentExpense",)),
    "sga": ("SG&A expense", ("SellingGeneralAndAdministrativeExpense", "GeneralAndAdministrativeExpense")),
    "operating_cash_flow": (
        "Operating cash flow",
        (
            "NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        ),
    ),
    "capex": (
        "Capital expenditure",
        ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
    ),
    "depreciation": (
        "Depreciation & amortization",
        (
            "DepreciationDepletionAndAmortization",
            "DepreciationAmortizationAndAccretionNet",
            "DepreciationAndAmortization",
            "Depreciation",
        ),
    ),
    "stock_compensation": ("Stock-based compensation", ("ShareBasedCompensation",)),
    "buybacks": ("Share buybacks", ("PaymentsForRepurchaseOfCommonStock",)),
    "dividends": ("Dividends paid", ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock")),
}

BALANCES: dict[str, tuple[str, tuple[str, ...]]] = {
    "assets": ("Total assets", ("Assets",)),
    "current_assets": ("Current assets", ("AssetsCurrent",)),
    "liabilities": ("Total liabilities", ("Liabilities",)),
    "current_liabilities": ("Current liabilities", ("LiabilitiesCurrent",)),
    "equity": (
        "Shareholders' equity",
        ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    ),
    "cash": (
        "Cash and equivalents",
        ("CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
    ),
    "short_investments": (
        "Short-term investments",
        ("MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"),
    ),
    "long_investments": (
        "Long-term marketable securities",
        ("MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent"),
    ),
    "receivables": ("Accounts receivable", ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent")),
    "inventory": ("Inventory", ("InventoryNet",)),
    "payables": ("Accounts payable", ("AccountsPayableCurrent", "AccountsPayableTradeCurrent")),
    "retained_earnings": ("Retained earnings", ("RetainedEarningsAccumulatedDeficit",)),
    "ppe": (
        "Property, plant & equipment",
        (
            "PropertyPlantAndEquipmentNet",
            "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization",
        ),
    ),
    # Building blocks of total debt. They are combined in ``_complete``.
    "_debt_noncurrent": (
        "Long-term debt",
        (
            "LongTermDebtNoncurrent",
            "LongTermDebtAndCapitalLeaseObligations",
            "ConvertibleDebtNoncurrent",
            "ConvertibleNotesPayableNoncurrent",
            "ConvertibleLongTermNotesPayable",
            "SeniorLongTermNotes",
            "LongTermNotesPayable",
            "LongTermNotesAndLoans",
            "LongTermLineOfCredit",
        ),
    ),
    "_debt_total": (
        "Long-term debt",
        (
            "LongTermDebt",
            "DebtLongtermAndShorttermCombinedAmount",
            "ConvertibleNotesPayable",
            "NotesPayable",
            "DebtInstrumentCarryingAmount",
        ),
    ),
    "_debt_current_all": ("Current debt", ("DebtCurrent",)),
    "_debt_current_maturities": (
        "Current maturities",
        (
            "LongTermDebtCurrent",
            "LongTermDebtAndCapitalLeaseObligationsCurrent",
            "ConvertibleDebtCurrent",
            "ConvertibleNotesPayableCurrent",
            "NotesPayableCurrent",
        ),
    ),
    "_short_borrowings": ("Short-term borrowings", ("ShortTermBorrowings", "CommercialPaper")),
}

SHARES = (
    "WeightedAverageNumberOfDilutedSharesOutstanding",
    "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    "WeightedAverageNumberOfSharesOutstandingBasic",
)

# For these businesses the balance sheet is the product, so an industrial DCF misleads.
# (tag, fact it is measured against, share above which the company counts as financial).
# Presence alone proves nothing: Cisco lends to customers and is not a bank.
FINANCIAL_SIGNS = (
    ("Deposits", "assets", 0.10),
    ("PremiumsEarnedNet", "revenue", 0.10),
    ("InterestAndDividendIncomeOperating", "revenue", 0.25),
    ("RealEstateInvestmentPropertyNet", "assets", 0.30),
)


class UnsupportedCompany(ValueError):
    """The filing data exists but this tool cannot read it honestly."""


@dataclass(frozen=True)
class Fact:
    """One number with its identity and where it came from."""

    id: str
    label: str
    value: float
    unit: str  # USD, shares, USD/share, ratio (shown as %), x, score
    period: str  # FY2025, TTM, latest
    end: str = ""
    source: str = ""  # XBRL tag, or "" for derived facts
    form: str = ""
    filed: str = ""
    accession: str = ""
    formula: str = ""
    inputs: tuple[str, ...] = ()
    note: str = ""

    @property
    def derived(self) -> bool:
        return not self.source

    def text(self) -> str:
        return format_value(self.value, self.unit)


def format_value(value: float | None, unit: str) -> str:
    if value is None:
        return "n/a"
    sign = "-" if value < 0 else ""
    size = abs(value)
    if unit in ("USD", "shares"):
        prefix = "$" if unit == "USD" else ""
        for scale, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
            if size >= scale:
                return f"{sign}{prefix}{size / scale:.2f}{suffix}"
        return f"{sign}{prefix}{size:,.0f}"
    if unit == "USD/share":
        return f"{sign}${size:,.2f}"
    if unit == "ratio":
        return f"{sign}{size * 100:.1f}%"
    if unit == "x":
        return f"{sign}{size:.1f}x"
    return f"{value:g}" if float(value).is_integer() else f"{value:.2f}"


@dataclass
class FactBook:
    """All facts for one company, addressable as ``field.period``."""

    cik: int
    name: str
    ticker: str
    years: list[str]  # oldest first, e.g. ["FY2021", ..., "FY2025"]
    current: str  # "TTM" when newer quarters exist, else the last fiscal year
    facts: dict[str, Fact] = field(default_factory=dict)
    gaps: list[str] = field(default_factory=list)
    financial: bool = False
    latest_filing: dict[str, str] = field(default_factory=dict)

    def add(self, fact: Fact) -> Fact:
        if not math.isfinite(fact.value):
            raise ValueError(f"non-finite fact {fact.id}")
        self.facts[fact.id] = fact
        return fact

    def derive(
        self, name: str, label: str, value: float, unit: str, period: str, formula: str, inputs, note: str = ""
    ) -> Fact:
        ids = tuple(i.id if isinstance(i, Fact) else i for i in inputs)
        return self.add(
            Fact(f"{name}.{period}", label, float(value), unit, period, formula=formula, inputs=ids, note=note)
        )

    def fact(self, name: str, period: str | None = None) -> Fact | None:
        return self.facts.get(f"{name}.{period or self.current}")

    def value(self, name: str, period: str | None = None) -> float | None:
        found = self.fact(name, period)
        return None if found is None else found.value

    def series(self, name: str, last: int | None = None) -> list[Fact]:
        """Fiscal-year values, oldest first, skipping years that were not reported."""
        years = self.years[-last:] if last else self.years
        return [f for y in years if (f := self.facts.get(f"{name}.{y}"))]

    def years_apart(self, before: str, after: str) -> int:
        return int(after[2:]) - int(before[2:])

    def reported(self) -> list[Fact]:
        return [f for f in self.facts.values() if not f.derived]

    def filing_url(self, accession: str) -> str:
        return f"https://www.sec.gov/Archives/edgar/data/{self.cik}/{accession.replace('-', '')}/"


def _day(text: str) -> date:
    return date.fromisoformat(text)


def _fiscal_years(gaap: dict, cutoff: str) -> dict[str, str]:
    """Map the company's own fiscal year names to the day each year ended.

    Naming differs: the year to 1 February 2026 is fiscal 2025 at Home Depot, the
    year to 25 January 2026 is fiscal 2026 at NVIDIA. SEC records the name on each
    filing. Years without an original filing are counted from the newest named one.
    """
    ends, filings = set(), {}
    for tag in (*FLOWS["revenue"][1], *FLOWS["net_income"][1]):
        for row in _rows(gaap, tag, "USD", ANNUAL_FORMS, cutoff):
            if 340 <= _span(row) <= 380:
                ends.add(row["end"])
                # A 10-K also repeats older years, so only its latest period carries the name.
                filing = filings.setdefault(row.get("accn", ""), {"end": "", "fy": None, "filed": row["filed"]})
                if row["end"] >= filing["end"]:
                    filing.update(end=row["end"], fy=row.get("fy"))
    named: dict[str, int] = {}
    for filing in sorted(filings.values(), key=lambda f: f["filed"]):
        fy, end = filing["fy"], filing["end"]
        if isinstance(fy, int) and 0 <= _day(end).year - fy <= 1:
            named.setdefault(end, fy)
    years: dict[str, str] = {}
    for end in sorted(ends):
        if end in named:
            year = named[end]
        elif named:
            anchor = max(named)
            year = named[anchor] - round((_day(anchor) - _day(end)).days / 365.25)
        else:  # 52/53-week years that end in the first days of January belong to the prior year
            year = _day(end).year - (1 if _day(end).month == 1 and _day(end).day <= 7 else 0)
        years[f"FY{year}"] = end
    return years


def _rows(taxonomy: dict, tag: str, unit: str, forms: tuple[str, ...], cutoff: str) -> list[dict]:
    """Well-formed rows for a tag, filed on or before the cutoff date."""
    good = []
    for row in taxonomy.get(tag, {}).get("units", {}).get(unit, []):
        value = row.get("val")
        if row.get("form") not in forms or isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if not math.isfinite(value) or not row.get("end") or not row.get("filed") or row["filed"] > cutoff:
            continue
        good.append(row)
    return good


def _span(row: dict) -> int:
    return (_day(row["end"]) - _day(row["start"])).days if row.get("start") else 0


def _newest(rows: list[dict]) -> dict | None:
    """The latest filing wins, so restatements replace the original number."""
    return max(rows, key=lambda r: (r["filed"], r.get("accn", ""))) if rows else None


def _to_fact(row: dict, name: str, label: str, tag: str, unit: str, period: str, note: str = "") -> Fact:
    return Fact(
        f"{name}.{period}",
        label,
        float(row["val"]),
        unit,
        period,
        end=row["end"],
        source=tag,
        form=row["form"],
        filed=row["filed"],
        accession=row.get("accn", ""),
        note=note,
    )


def build_book(companyfacts: dict, *, ticker: str = "", cutoff: str | None = None, max_years: int = 10) -> FactBook:
    """Read annual history plus trailing twelve months from an SEC response.

    ``cutoff`` (YYYY-MM-DD) hides everything filed later, so a past date gives
    the picture an investor had on that day.
    """
    cutoff = cutoff or date.today().isoformat()
    _day(cutoff)
    taxonomies = companyfacts.get("facts") or {}
    gaap, dei = taxonomies.get("us-gaap") or {}, taxonomies.get("dei") or {}
    name = str(companyfacts.get("entityName") or ticker or "Unknown company")
    if not gaap:
        reason = "it reports under IFRS" if "ifrs-full" in taxonomies else "it has no US-GAAP data"
        raise UnsupportedCompany(f"{name}: {reason}. Atlas currently reads US-GAAP 10-K and 10-Q filers only.")

    ends = _fiscal_years(gaap, cutoff)
    if not ends:
        raise UnsupportedCompany(f"{name}: no full-year 10-K data filed by {cutoff}.")
    years = sorted(ends, key=lambda y: ends[y])[-max_years:]
    book = FactBook(int(companyfacts["cik"]), name, ticker.upper(), years, years[-1])

    for key, (label, tags) in FLOWS.items():
        for year in years:
            _pick_flow(book, gaap, key, label, tags, year, ends[year], cutoff)
    for key, (label, tags) in BALANCES.items():
        for year in years:
            _pick_balance(book, gaap, key, label, tags, year, ends[year], ANNUAL_FORMS, cutoff)
    for year in years:
        _pick_shares(book, gaap, year, ends[year], cutoff, annual=True)

        eps = [
            r
            for r in _rows(gaap, "EarningsPerShareDiluted", "USD/shares", ANNUAL_FORMS, cutoff)
            if r["end"] == ends[year] and 340 <= _span(r) <= 380
        ]
        if best := _newest(eps):
            book.add(
                _to_fact(
                    best, "eps_diluted", "Diluted earnings per share", "EarningsPerShareDiluted", "USD/share", year
                )
            )

    _add_trailing(book, gaap, ends[years[-1]], cutoff)
    for period in [*years, *(["TTM"] if book.current == "TTM" else [])]:
        _complete(book, period)
    _add_cover_page(book, dei, cutoff)
    _find_gaps(book, gaap, ends[years[-1]], cutoff)
    return book


def _pick_flow(book, gaap, key, label, tags, period, end, cutoff) -> None:
    for tag in tags:
        rows = [r for r in _rows(gaap, tag, "USD", ANNUAL_FORMS, cutoff) if r["end"] == end and 340 <= _span(r) <= 380]
        if best := _newest(rows):
            book.add(_to_fact(best, key, label, tag, "USD", period))
            return


def _pick_balance(book, gaap, key, label, tags, period, end, forms, cutoff) -> None:
    for tag in tags:
        rows = [r for r in _rows(gaap, tag, "USD", forms, cutoff) if r["end"] == end and not r.get("start")]
        if best := _newest(rows):
            book.add(_to_fact(best, key, label, tag, "USD", period))
            return


def _pick_shares(book, gaap, period, end, cutoff, *, annual: bool) -> None:
    low, high = (340, 380) if annual else (80, 100)
    for tag in SHARES:
        rows = [
            r
            for r in _rows(gaap, tag, "shares", ANNUAL_FORMS if annual else QUARTER_FORMS, cutoff)
            if r["end"] == end and low <= _span(r) <= high and r["val"] > 0
        ]
        if best := _newest(rows):
            book.add(_to_fact(best, "diluted_shares", "Diluted shares", tag, "shares", period))
            return


def _add_trailing(book: FactBook, gaap: dict, year_end: str, cutoff: str) -> None:
    """Trailing twelve months = last fiscal year + this year to date - last year to date."""
    fiscal_end = _day(year_end)
    year = book.years[-1]
    newer = [
        r["end"]
        for tag in FLOWS["revenue"][1]
        for r in _rows(gaap, tag, "USD", QUARTER_FORMS, cutoff)
        if 70 <= (_day(r["end"]) - fiscal_end).days <= 300 and 70 <= _span(r) <= 300
    ]
    if not newer:
        return
    end = max(newer)
    pending: dict[str, Fact] = {}
    for key, (label, tags) in FLOWS.items():
        base = book.fact(key, year)
        parts = base and _bridge(gaap, base, tags, fiscal_end, end, cutoff)
        if not parts:
            continue
        tag, to_date, prior = parts
        pending[key] = Fact(
            f"{key}.TTM",
            label,
            base.value + to_date["val"] - prior["val"],
            "USD",
            "TTM",
            end=end,
            source=tag,
            form=to_date["form"],
            filed=to_date["filed"],
            accession=to_date.get("accn", ""),
            formula=f"{year} + year to date - prior year to date",
            inputs=(base.id,),
        )
        if key == "revenue" and prior["val"] > 0:
            growth = to_date["val"] / prior["val"] - 1
            pending["_growth"] = Fact(
                "revenue_growth.TTM",
                "Revenue growth, year to date vs a year earlier",
                growth,
                "ratio",
                "TTM",
                end=end,
                formula="revenue year to date / same period last year - 1",
                inputs=("revenue.TTM",),
            )
    # A half-built trailing year would mix periods, so it is all or nothing on the core lines.
    core = [
        k for k in ("revenue", "net_income", "operating_income", "operating_cash_flow", "capex") if book.fact(k, year)
    ]
    if not all(k in pending for k in core):
        book.gaps.append(f"Quarter ending {end} could not be bridged to a trailing year; {year} is used instead.")
        return
    for fact in pending.values():
        book.add(fact)
    for key, (label, tags) in BALANCES.items():
        _pick_balance(book, gaap, key, label, tags, "TTM", end, QUARTER_FORMS, cutoff)
    _pick_shares(book, gaap, "TTM", end, cutoff, annual=False)
    book.current = "TTM"


def _bridge(gaap, base: Fact, tags, fiscal_end: date, end: str, cutoff: str) -> tuple[str, dict, dict] | None:
    """This year to date and the same months last year, from one tag.

    Companies sometimes switch tags between the 10-K and the next 10-Q. Another tag
    is accepted only if it reported the same full-year value.
    """
    for tag in dict.fromkeys((base.source, *tags)):
        if tag != base.source:
            same = [
                r for r in _rows(gaap, tag, "USD", ANNUAL_FORMS, cutoff) if r["end"] == base.end and _span(r) >= 340
            ]
            if not same or _newest(same)["val"] != base.value:
                continue
        rows = [r for r in _rows(gaap, tag, "USD", QUARTER_FORMS, cutoff) if r.get("start")]
        to_date = _newest([r for r in rows if r["end"] == end and abs((_day(r["start"]) - fiscal_end).days - 1) <= 7])
        if to_date is None:
            continue
        length = _span(to_date)
        prior = _newest(
            [r for r in rows if abs((_day(end) - _day(r["end"])).days - 364) <= 10 and abs(_span(r) - length) <= 8]
        )
        if prior is not None:
            return tag, to_date, prior
    return None


def _complete(book: FactBook, period: str) -> None:
    """Fill lines that follow from reported ones, and combine the debt tags."""
    get = lambda name: book.fact(name, period)  # noqa: E731 - local shorthand
    revenue, cost, gross = get("revenue"), get("cost_of_revenue"), get("gross_profit")
    if gross is None and revenue and cost:
        book.derive(
            "gross_profit",
            "Gross profit",
            revenue.value - cost.value,
            "USD",
            period,
            "revenue - cost of revenue",
            (revenue, cost),
        )
    pretax, interest = get("pretax_income"), get("interest_expense")
    if get("operating_income") is None and pretax:
        extra = interest.value if interest else 0.0
        parts = (pretax, interest) if interest else (pretax,)
        book.derive(
            "operating_income",
            "Operating income",
            pretax.value + extra,
            "USD",
            period,
            "pre-tax income + interest expense",
            parts,
            "No operating income line was reported, so EBIT is used.",
        )
    assets, equity = get("assets"), get("equity")
    if get("liabilities") is None and assets and equity:
        book.derive(
            "liabilities",
            "Total liabilities",
            assets.value - equity.value,
            "USD",
            period,
            "assets - equity",
            (assets, equity),
        )
    cash_flow, capex = get("operating_cash_flow"), get("capex")
    if cash_flow and capex:
        book.derive(
            "free_cash_flow",
            "Free cash flow",
            cash_flow.value - capex.value,
            "USD",
            period,
            "operating cash flow - capex",
            (cash_flow, capex),
        )

    if assets is None:
        return
    noncurrent, total = get("_debt_noncurrent"), get("_debt_total")
    current, maturities, borrowings = (
        get("_debt_current_all"),
        get("_debt_current_maturities"),
        get("_short_borrowings"),
    )
    if noncurrent or not total:
        parts = [noncurrent, current] if current else [noncurrent, maturities, borrowings]
    else:
        parts = [total, current or borrowings]
    parts = [p for p in parts if p]
    note = "" if parts else "No debt tag was reported for this period."
    year_end = book.fact("total_debt", book.years[-1])
    if not parts and period == "TTM" and year_end and year_end.value > 0:
        parts, note = [year_end], f"The latest quarter tags no debt, so the {book.years[-1]} figure is used."
        book.gaps.append(note)
    formula = " + ".join(p.label.lower() for p in parts) or "no debt reported"
    debt = book.derive("total_debt", "Total debt", sum(p.value for p in parts), "USD", period, formula, parts, note)

    liquid = [f for f in (get("cash"), get("short_investments"), get("long_investments")) if f]
    if liquid:
        cash = book.derive(
            "liquid_assets",
            "Cash and securities",
            sum(f.value for f in liquid),
            "USD",
            period,
            " + ".join(f.label.lower() for f in liquid),
            liquid,
        )
        book.derive(
            "net_debt",
            "Net debt",
            debt.value - cash.value,
            "USD",
            period,
            "total debt - cash and securities",
            (debt, cash),
        )


def _add_cover_page(book: FactBook, dei: dict, cutoff: str) -> None:
    """Share count and public float from filing covers, plus the share count to value with."""
    forms = ANNUAL_FORMS + QUARTER_FORMS
    newest = max(f.filed for f in book.reported())
    book.latest_filing = next(
        {"form": f.form, "filed": f.filed, "end": f.end, "url": book.filing_url(f.accession)}
        for f in book.reported()
        if f.filed == newest
    )
    # Some companies report cover values per share class only, leaving years-old totals behind.
    fresh = lambda row: (_day(newest) - _day(row["end"])).days <= 200  # noqa: E731
    cover = [
        r
        for r in _rows(dei, "EntityCommonStockSharesOutstanding", "shares", forms, cutoff)
        if r["val"] > 0 and fresh(r)
    ]
    outstanding = None
    if cover:
        row = max(cover, key=lambda r: (r["end"], r["filed"]))
        outstanding = book.add(
            _to_fact(
                row,
                "shares_outstanding",
                "Shares outstanding",
                "EntityCommonStockSharesOutstanding",
                "shares",
                "latest",
            )
        )
    floats = [r for r in _rows(dei, "EntityPublicFloat", "USD", ANNUAL_FORMS, cutoff) if r["val"] > 0]
    if floats:
        row = max(floats, key=lambda r: (r["end"], r["filed"]))
        if (_day(newest) - _day(row["end"])).days <= 900:
            book.add(
                _to_fact(
                    row,
                    "public_float",
                    "Public float",
                    "EntityPublicFloat",
                    "USD",
                    "latest",
                    "Market value held by non-affiliates, from the 10-K cover.",
                )
            )

    diluted = book.fact("diluted_shares") or book.fact("diluted_shares", book.years[-1])
    options = [f for f in (diluted, outstanding) if f]
    if not options:
        return
    chosen = max(options, key=lambda f: f.value)
    note = "The larger of diluted and outstanding shares, to be conservative."
    if len(options) == 2 and chosen.value > 1.5 * min(f.value for f in options):
        chosen = max(options, key=lambda f: f.end)
        note = "Share counts disagree by more than half, probably a split; the newer count is used."
        book.gaps.append(note)
    book.derive(
        "valuation_shares",
        "Shares used for valuation",
        chosen.value,
        "shares",
        "latest",
        chosen.label.lower(),
        (chosen,),
        note,
    )


def _find_gaps(book: FactBook, gaap: dict, year_end: str, cutoff: str) -> None:
    for key, label in (
        ("revenue", "revenue"),
        ("operating_income", "operating income"),
        ("operating_cash_flow", "operating cash flow"),
        ("capex", "capital expenditure"),
        ("equity", "shareholders' equity"),
    ):
        if book.fact(key) is None:
            book.gaps.append(f"No {label} reported for {book.current}.")
    year = book.years[-1]
    if len(book.years) > 1:
        before = book.years[-2]
        if book.fact("short_investments", before) and not book.fact("short_investments", year):
            book.gaps.append(f"Short-term investments are not tagged for {year}, so cash may be understated.")
    for tag, against, share in FINANCIAL_SIGNS:
        rows = [
            r
            for r in _rows(gaap, tag, "USD", ANNUAL_FORMS, cutoff)
            if r["end"] == year_end and (not r.get("start") or _span(r) >= 340)
        ]
        whole = book.value(against, year)
        if rows and (whole is None or whole <= 0 or _newest(rows)["val"] >= share * whole):
            book.financial = True
    debt, interest = book.fact("total_debt"), book.fact("interest_expense")
    if debt and not debt.inputs and interest and interest.value > 0:
        book.gaps.append("Interest expense is reported but no debt tag was found, so debt is probably understated.")
    if book.fact("current_assets") is None and book.fact("operating_income") is None:
        book.financial = True
    if book.financial:  # lending and deposits run through these cash flows, so the figure means nothing
        for fact_id in [i for i in book.facts if i.startswith("free_cash_flow.")]:
            del book.facts[fact_id]
