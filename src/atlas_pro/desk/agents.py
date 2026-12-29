"""The 50 agents and what each one concludes about a company.

Every agent ends in one of four states, and the report shows all 50:

``done``    reached a conclusion from the filings, with the facts it used
``model``   needs a language model (``--model``) to say anything useful
``input``   needs data a stock report does not have, such as your portfolio
``refused`` will not do it by design, such as placing an order

To change an agent, edit its function below. To add a rule, write a function
that takes a :class:`Desk` and returns a :class:`Finding`, and register it with
``@agent("A033")``. Nothing else needs to change.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files

from .facts import Fact, FactBook, format_value
from .valuation import SCENARIOS, Valuation, position

POSITIVE, NEUTRAL, NEGATIVE = "positive", "neutral", "negative"


@dataclass(frozen=True)
class Check:
    label: str
    passed: bool | None  # None = the data needed is missing
    shown: str = ""
    fact: str = ""


@dataclass
class Finding:
    agent_id: str
    role: str
    team: str
    status: str
    headline: str
    stance: str | None = None
    evidence: list[str] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)


@dataclass
class Desk:
    """Everything an agent may look at."""

    book: FactBook
    valuation: Valuation
    findings: dict[str, Finding] = field(default_factory=dict)

    def fact(self, name: str, period: str | None = None) -> Fact | None:
        """Look in the current period, then the last fiscal year, then the undated facts."""
        if period:
            return self.book.fact(name, period)
        return self.book.fact(name) or self.book.fact(name, self.book.years[-1]) or self.book.fact(name, "latest")

    def value(self, name: str, period: str | None = None) -> float | None:
        found = self.fact(name, period)
        return None if found is None else found.value

    def text(self, name: str, period: str | None = None) -> str:
        found = self.fact(name, period)
        return "n/a" if found is None else found.text()


Result = tuple[str, str | None, list]  # headline, stance, evidence (facts or checks)
RULES: dict[str, Callable[[Desk], Result | None]] = {}

NEEDS_INPUT = {
    "A043": "Needs peers: run `atlas compare` with two or more tickers.",
    "A045": "Needs an option chain.",
    "A061": "Needs macro series (set FRED_API_KEY and use `atlas lab core refresh-macro`).",
    "A062": "Needs macro series (FRED).",
    "A063": "Needs macro series (FRED, BLS).",
    "A064": "Needs currency and commodity series.",
    "A065": "Needs a daily price history (`atlas lab daily-bars`).",
    "A071": "Needs a cross-section of stocks (`atlas lab quant`).",
    "A072": "Needs a training dataset to audit (`atlas lab quant`).",
    "A073": "Needs dated events and price history.",
    "A074": "Needs an alternative dataset to evaluate.",
    "A075": "Needs a backtest to audit (`atlas tour` shows one).",
    "A081": "Needs your holdings.",
    "A082": "Needs your holdings and their return history.",
    "A084": "Needs your holdings.",
    "A085": "Needs your account type, tax lots and residency.",
    "A092": "Needs a live bid and ask.",
    "A093": "Needs your margin account.",
    "A094": "Needs your fills.",
    "A104": "Needs past forecasts that have since resolved.",
}


@lru_cache(maxsize=1)
def roster() -> list[dict]:
    """All 50 agents with their team, role, method and deliverable."""
    package = files("atlas_pro")
    agents = json.loads(package.joinpath("config", "agents.json").read_text(encoding="utf-8"))
    skills = json.loads(package.joinpath("role_skills.json").read_text(encoding="utf-8"))
    keep = ("method", "deliverable", "critical_failure", "challenge_case")
    return [
        {
            "id": a["agent_id"],
            "role": a["role"],
            "team": a["team"],
            **{k: skills[a["agent_id"]].get(k, "") for k in keep},
        }
        for a in agents
    ]


def agent(agent_id: str):
    def register(rule: Callable[[Desk], Result | None]):
        RULES[agent_id] = rule
        return rule

    return register


def run_agents(book: FactBook, valuation: Valuation) -> Desk:
    """Run every agent in roster order. The CIO goes last because it reads the others."""
    desk = Desk(book, valuation)
    for person in sorted(roster(), key=lambda p: (p["id"] in ("A011", "A015"), p["id"] == "A011")):
        desk.findings[person["id"]] = _run_one(desk, person)
    desk.findings = {p["id"]: desk.findings[p["id"]] for p in roster()}
    return desk


def _run_one(desk: Desk, person: dict) -> Finding:
    base = {"agent_id": person["id"], "role": person["role"], "team": person["team"]}
    rule = RULES.get(person["id"])
    result = rule(desk) if rule else None
    if result:
        headline, stance, used = result
        checks = [u for u in used if isinstance(u, Check)]
        evidence = [u.id for u in used if isinstance(u, Fact)] + [c.fact for c in checks if c.fact]
        status = "refused" if person["id"] in ("A083", "A091", "A095") else "done"
        return Finding(
            **base,
            status=status,
            headline=headline,
            stance=stance,
            evidence=list(dict.fromkeys(evidence)),
            checks=checks,
        )
    if rule and desk.book.financial:
        return Finding(
            **base, status="input", headline="This method does not suit a bank, insurer or property company."
        )
    if person["id"] in NEEDS_INPUT:
        return Finding(**base, status="input", headline=NEEDS_INPUT[person["id"]])
    if rule:
        return Finding(**base, status="input", headline="The filings do not report the lines this agent needs.")
    return Finding(**base, status="model", headline="Needs a language model: add --model.")


# --- checks -----------------------------------------------------------------


def _check(desk: Desk, label: str, name: str, test: Callable[[float], bool], period: str | None = None) -> Check:
    fact = desk.fact(name, period)
    return Check(
        label,
        None if fact is None else test(fact.value),
        "" if fact is None else fact.text(),
        "" if fact is None else fact.id,
    )


def _verdict(checks: list[Check], minimum: int = 3) -> tuple[str, str | None]:
    known = [c for c in checks if c.passed is not None]
    passed = sum(bool(c.passed) for c in known)
    summary = f"{passed} of {len(known)} checks pass"
    if len(known) < minimum:
        return summary, None
    share = passed / len(known)
    return summary, POSITIVE if share >= 0.7 else NEGATIVE if share <= 0.4 else NEUTRAL


def _persona(checks: list[Check], good: str, bad: str) -> Result | None:
    summary, stance = _verdict(checks)
    if stance is None:
        return None
    failed = [c.label for c in checks if c.passed is False]
    text = {POSITIVE: good, NEUTRAL: "Mixed picture", NEGATIVE: bad}[stance]
    return f"{text}: {summary}" + (f". Fails: {'; '.join(failed[:3])}." if failed else "."), stance, checks


def _debt_ok(desk: Desk) -> Check:
    """Net cash passes outright; otherwise operating profit must cover interest five times."""
    net, coverage = desk.fact("net_debt"), desk.fact("interest_coverage")
    if net and net.value <= 0:
        return Check("Debt is easy to carry", True, f"net cash {format_value(-net.value, 'USD')}", net.id)
    if coverage is None:
        return Check("Debt is easy to carry", None)
    return Check("Debt is easy to carry", coverage.value >= 5, f"interest covered {coverage.text()}", coverage.id)


def _always_cash(desk: Desk) -> Check:
    history = desk.book.series("free_cash_flow", 5)
    if len(history) < 3:
        return Check("Free cash flow positive every year", None)
    good = sum(f.value > 0 for f in history)
    return Check(
        "Free cash flow positive every year", good == len(history), f"{good} of {len(history)} years", history[-1].id
    )


# --- governance and data ----------------------------------------------------


@agent("A012")
def policy(desk: Desk) -> Result:
    return "Research only. No broker is connected and no order can be created.", None, []


@agent("A013")
def planner(desk: Desk) -> Result:
    todo = list(desk.book.gaps)
    if desk.valuation.price is None:
        todo.append("No share price was given, so nothing can be said about value for money. Add --price or --quote.")
    if desk.valuation.withheld:
        todo.append(desk.valuation.withheld)
    return (
        ("Open questions: " + " ".join(todo))
        if todo
        else "All core lines are present. Next: read the risk factors in the latest 10-K.",
        None,
        [],
    )


@agent("A014")
def evidence_quality(desk: Desk) -> Result:
    core = (
        "revenue",
        "operating_income",
        "net_income",
        "operating_cash_flow",
        "capex",
        "assets",
        "equity",
        "diluted_shares",
    )
    have = [f for k in core if (f := desk.fact(k))]
    latest = desk.fact("revenue") or desk.fact("net_income")
    stance = None if len(have) == len(core) else NEGATIVE
    return (
        f"{len(have)} of {len(core)} core lines found. Figures run to {latest.end if latest else 'an unknown date'}.",
        stance,
        have,
    )


@agent("A021")
def market_feed(desk: Desk) -> Result | None:
    price = desk.fact("price", "latest")
    return (f"Using {price.text()}: {price.formula}.", None, [price]) if price else ("No price supplied.", None, [])


@agent("A022")
def normalizer(desk: Desk) -> Result:
    reported = desk.book.reported()
    filings = {f.accession for f in reported if f.accession}
    span = f"{desk.book.years[0]} to {desk.book.years[-1]}" + (
        " plus trailing twelve months" if desk.book.current == "TTM" else ""
    )
    return f"{len(reported)} reported facts from {len(filings)} filings, {span}.", None, []


@agent("A023")
def events(desk: Desk) -> Result:
    last = desk.book.latest_filing
    return (
        f"Newest filing used: {last['form']} for the period to {last['end']}, filed {last['filed']}. News is not read.",
        None,
        [],
    )


@agent("A024")
def reconcile(desk: Desk) -> Result | None:
    """Do the statements agree with themselves? Only where every part was reported separately."""
    tested, broken = [], []
    for year in desk.book.years[-5:]:
        whole, cost, gross = (desk.book.fact(k, year) for k in ("revenue", "cost_of_revenue", "gross_profit"))
        if whole and cost and gross and not gross.derived:
            tested.append(gross)
            if abs(whole.value - cost.value - gross.value) > 0.005 * whole.value:
                broken.append(f"gross profit {year}")
        assets, owed, equity = (desk.book.fact(k, year) for k in ("assets", "liabilities", "equity"))
        if assets and owed and equity and not owed.derived:
            tested.append(assets)
            # Minority and redeemable interests sit between liabilities and equity.
            if owed.value + equity.value > assets.value * 1.005 or owed.value + equity.value < assets.value * 0.9:
                broken.append(f"balance sheet {year}")
    if not tested:
        return None
    if broken:
        return f"{len(broken)} of {len(tested)} cross-checks do not tie: {', '.join(broken)}.", NEGATIVE, tested
    return f"All {len(tested)} cross-checks tie out (gross profit and balance sheet identities).", None, tested


@agent("A025")
def lineage(desk: Desk) -> Result:
    reported = desk.book.reported()
    linked = sum(bool(f.accession) for f in reported)
    return (
        f"{linked} of {len(reported)} reported facts link to a filing; {len(desk.book.facts) - len(reported)} derived facts carry a formula.",
        None,
        [],
    )


# --- fundamentals -----------------------------------------------------------


@agent("A031")
def business_model(desk: Desk) -> Result | None:
    margin, capex = desk.fact("gross_margin"), desk.fact("capex_intensity")
    operating = desk.fact("operating_margin")
    if not operating or not capex:
        return None
    weight = (
        "capital-light"
        if capex.value < 0.05
        else "capital-heavy"
        if capex.value > 0.12
        else "moderately capital-intensive"
    )
    lead = (
        f"Keeps {margin.text()} of each sale after direct costs and {operating.text()} after all operating costs"
        if margin
        else f"Operating margin is {operating.text()}"
    )
    return (
        f"{lead}. A {weight} business ({capex.text()} of revenue goes to capex).",
        None,
        [f for f in (margin, operating, capex) if f],
    )


@agent("A032")
def growth(desk: Desk) -> Result | None:
    recent, long = (
        desk.fact("revenue_growth"),
        desk.fact("revenue_cagr_5y", "latest") or desk.fact("revenue_cagr_3y", "latest"),
    )
    if not recent or not long:
        return None
    change = recent.value - long.value
    trend = "speeding up" if change > 0.03 else "slowing down" if change < -0.03 else "steady"
    stance = POSITIVE if recent.value > 0.08 and trend != "slowing down" else NEGATIVE if recent.value < 0 else NEUTRAL
    return (
        f"Revenue growth is {trend}: {recent.text()} now against {long.text()} a year over the longer run.",
        stance,
        [recent, long],
    )


@agent("A033")
def moat(desk: Desk) -> Result | None:
    returns, spread, gross = (
        desk.fact("roic_avg", "latest"),
        desk.fact("roic_range", "latest"),
        desk.fact("gross_margin_range", "latest"),
    )
    if not returns:
        return None
    steady = gross is None or gross.value <= 0.08
    if returns.value >= 0.20 and steady:
        text, stance = "Numbers consistent with a moat", POSITIVE
    elif returns.value >= 0.12:
        text, stance = (
            "Good returns, but not steady enough to call a moat" if not steady else "Decent returns, moat unproven",
            NEUTRAL,
        )
    else:
        text, stance = "No sign of a moat in the returns", NEGATIVE
    extra = f"; gross margin moved within {gross.value * 100:.1f} points" if gross else ""
    return (
        f"{text}: return on capital averaged {returns.text()}{extra}.",
        stance,
        [f for f in (returns, spread, gross) if f],
    )


@agent("A034")
def capital_allocation(desk: Desk) -> Result | None:
    shares, sbc, buybacks = desk.fact("share_change", "latest"), desk.fact("stock_compensation"), desk.fact("buybacks")
    if not shares:
        return None
    way = "shrank" if shares.value < -0.001 else "grew" if shares.value > 0.001 else "was flat"
    text = f"Share count {way} {abs(shares.value) * 100:.1f}% ({shares.formula.split(' - 1')[0]})"
    if buybacks and buybacks.value > 0 and sbc:
        text += f". Buybacks of {buybacks.text()} against {sbc.text()} of stock pay"
    stance = POSITIVE if shares.value < -0.01 else NEGATIVE if shares.value > 0.03 else NEUTRAL
    return text + ".", stance, [f for f in (shares, buybacks, sbc) if f]


@agent("A035")
def forensics(desk: Desk) -> Result | None:
    score, cooked, zone, accruals = (desk.fact(n) for n in ("piotroski", "beneish_m", "altman_z", "accruals"))
    found = [f for f in (score, cooked, zone, accruals) if f]
    if len(found) < 2:
        return None
    flags = []
    if cooked and cooked.value > -1.78:
        flags.append(f"Beneish M-score {cooked.text()} is above -1.78 (fast growth alone can cause this)")
    if zone and zone.value < 1.1:
        flags.append(f"Altman Z'' {zone.text()} is in the distress zone")
    if accruals and accruals.value > 0.10:
        flags.append(f"profit runs {accruals.text()} of assets ahead of cash")
    if score and score.value <= 3:
        flags.append(f"Piotroski F-score is only {score.text()}")
    if flags:
        return "Red flags: " + "; ".join(flags) + ".", NEGATIVE, found
    parts = [f"{f.label} {f.text()}" for f in (score, cooked, zone) if f]
    return "No accounting red flags. " + ", ".join(parts) + ".", POSITIVE, found


# --- valuation --------------------------------------------------------------


@agent("A041")
def dcf_analyst(desk: Desk) -> Result:
    v = desk.valuation
    if not v.ok:
        return f"DCF withheld. {v.withheld}", None, []
    text = f"Worth {format_value(v.values['base'], 'USD/share')} a share in the base case ({format_value(v.values['bear'], 'USD/share')} to {format_value(v.values['bull'], 'USD/share')})"
    where = position(v)
    stance = (
        None
        if not v.price
        else POSITIVE
        if where.startswith("BELOW")
        else NEGATIVE
        if where.startswith("ABOVE")
        else NEUTRAL
    )
    return (
        text
        + (f", against a price of {desk.text('price', 'latest')}." if v.price else ".")
        + (f" Caution: {v.caution}" if v.caution else ""),
        stance,
        [desk.fact(f"value_{k}", "latest") for k in SCENARIOS],
    )


@agent("A042")
def reverse_analyst(desk: Desk) -> Result | None:
    v = desk.valuation
    if not v.ok:
        return "There is no valuation to run backwards.", None, []
    if not v.price:
        return "Give a price to see what growth it assumes.", None, []
    past = desk.fact("revenue_cagr_5y", "latest") or desk.fact("revenue_cagr_3y", "latest")
    if v.implied_growth is None:
        return (
            v.implied_note,
            NEGATIVE if v.implied_note.startswith("No growth") else None,
            [desk.fact("price", "latest")],
        )
    implied = desk.fact("implied_growth", "latest")
    text = f"The price assumes revenue grows {implied.text()} a year for {v.shared['years']} years"
    if not past:
        return text + ".", None, [implied]
    stance = (
        POSITIVE if implied.value < past.value - 0.03 else NEGATIVE if implied.value > past.value + 0.03 else NEUTRAL
    )
    return f"{text}. The company managed {past.text()} ({past.label.split(', ')[-1]}).", stance, [implied, past]


@agent("A044")
def scenarios(desk: Desk) -> Result | None:
    v = desk.valuation
    if not v.ok:
        return None
    parts = [
        f"{k} {v.drivers[k]['first_year_growth']:.0%} growth and {v.drivers[k]['final_margin']:.0%} margin"
        for k in SCENARIOS
    ]
    return (
        "Assumes " + ", ".join(parts) + ". No probabilities are attached: none have been validated.",
        None,
        [desk.fact("revenue"), desk.fact("operating_margin")],
    )


# --- investor council -------------------------------------------------------


@agent("A051")
def buffett_graham(desk: Desk) -> Result | None:
    v = desk.valuation
    margin = None if not v.ok or not v.price else v.price.value <= 0.75 * v.values["base"]
    checks = [
        _check(desk, "Return on capital of 15% or more, averaged", "roic_avg", lambda x: x >= 0.15, "latest"),
        _check(
            desk, "Steady operating margin (within 10 points)", "operating_margin_range", lambda x: x <= 0.10, "latest"
        ),
        _always_cash(desk),
        _debt_ok(desk),
        _check(desk, "Share count not rising", "share_change", lambda x: x <= 0.001, "latest"),
        Check(
            "Price 25% or more below base value",
            margin,
            "" if margin is None else f"{desk.text('price', 'latest')} against {desk.text('value_base', 'latest')}",
            "" if margin is None else "value_base.latest",
        ),
    ]
    return _persona(checks, "A quality business", "Not a quality business at a fair price")


@agent("A052")
def munger(desk: Desk) -> Result | None:
    now, normal = desk.fact("operating_margin"), desk.fact("operating_margin_avg", "latest")
    peak = None if not now or not normal else now.value - normal.value <= 0.05
    checks = [
        _debt_ok(desk),
        _check(desk, "Profit is backed by cash", "accruals", lambda x: x <= 0.05),
        _check(desk, "Stock pay under 5% of revenue", "sbc_ratio", lambda x: x <= 0.05),
        _check(desk, "Books do not resemble past manipulators", "beneish_m", lambda x: x <= -1.78),
        _check(desk, "Far from financial distress", "altman_z", lambda x: x >= 1.1),
        Check(
            "Margins are not at an unusual peak",
            peak,
            "" if peak is None else f"{now.text()} now, {normal.text()} average",
            "" if peak is None else now.id,
        ),
    ]
    return _persona(checks, "Few ways for the business itself to blow up", "Several ways for the business to blow up")


@agent("A053")
def marks(desk: Desk) -> Result | None:
    v = desk.valuation
    if not v.ok or not v.price:
        missing = "price" if v.ok else "valuation"
        return f"Cannot judge the price paid without a {missing}.", None, []
    past, price = desk.value("revenue_cagr_5y", "latest"), v.price.value
    drop = v.values["bear"] / price - 1
    implied = (
        None
        if past is None
        else (v.implied_growth is not None and v.implied_growth <= past)
        or v.implied_note.startswith("The price is below")
    )
    checks = [
        Check(
            "Price asks for less growth than history",
            implied,
            desk.text("implied_growth", "latest"),
            "implied_growth.latest" if v.implied_growth is not None else "",
        ),
        Check("Loses under 40% if the bear case is right", drop > -0.40, f"{drop:+.0%}", "value_bear.latest"),
        _check(desk, "Free cash flow yield of 4% or more", "fcf_yield", lambda x: x >= 0.04, "latest"),
        Check(
            "Price is not above the bull case",
            price <= max(v.values.values()),
            desk.text("value_bull", "latest"),
            "value_bull.latest",
        ),
    ]
    return _persona(checks, "Risk is being paid for", "Optimism is already in the price")


@agent("A054")
def damodaran(desk: Desk) -> Result | None:
    v = desk.valuation
    if not v.ok:
        return None
    tail = v.base["terminal_value_share"]
    best = max((f.value for f in desk.book.series("operating_margin", 5)), default=None)
    story = (
        None
        if not v.price
        else v.implied_growth is not None and v.implied_growth <= v.drivers["base"]["first_year_growth"]
    )
    checks = [
        _check(
            desk, f"Earns more than its {v.shared['wacc']:.0%} cost of capital", "roic", lambda x: x > v.shared["wacc"]
        ),
        Check(
            "Assumed margin has been achieved before",
            None if best is None else v.drivers["base"]["final_margin"] <= best + 1e-9,
            f"{v.drivers['base']['final_margin']:.1%} assumed",
            "operating_margin_avg.latest" if desk.fact("operating_margin_avg", "latest") else "",
        ),
        Check("Under 75% of value sits beyond year 10", tail < 0.75, f"{tail:.0%}", "value_base.latest"),
        Check(
            "Worth something even in the bear case",
            v.values["bear"] > 0,
            desk.text("value_bear", "latest"),
            "value_bear.latest",
        ),
        Check(
            "The price's story fits the company's growth",
            story,
            desk.text("implied_growth", "latest"),
            "implied_growth.latest" if v.implied_growth is not None else "",
        ),
    ]
    return _persona(checks, "Story and numbers agree", "The story outruns the numbers")


@agent("A055")
def dalio(desk: Desk) -> Result | None:
    checks = [
        _check(desk, "Current assets cover current bills", "current_ratio", lambda x: x >= 1.0),
        _debt_ok(desk),
        _always_cash(desk),
        _check(desk, "Altman Z'' in the safe zone (above 2.6)", "altman_z", lambda x: x > 2.6),
    ]
    result = _persona(checks, "Built to survive a downturn", "Fragile in a downturn")
    return result and (result[0] + " No macro view: that needs FRED data.", result[1], result[2])


# --- risk, trading, audit ---------------------------------------------------


@agent("A083")
def kelly(desk: Desk) -> Result:
    return "Will not size a position: the scenario probabilities are not validated.", None, []


@agent("A091")
def order_composer(desk: Desk) -> Result:
    return "Will not draft an order. Research and execution are kept apart.", None, []


@agent("A095")
def execution(desk: Desk) -> Result:
    return "Denied. There is no live order path in this codebase.", None, []


@agent("A101")
def red_team(desk: Desk) -> Result | None:
    """The worst checks from everyone else, plus the largest downside."""
    failed, seen = [], set()
    for finding in desk.findings.values():
        for check in finding.checks:
            if check.passed is False and check.label not in seen:
                seen.add(check.label)
                failed.append(check)
    v = desk.valuation
    parts = [f'"{c.label}" fails' + (f" ({c.shown})" if c.shown else "") for c in failed[:4]]
    if v.ok and v.price:
        parts.insert(0, f"the bear case is {v.values['bear'] / v.price.value - 1:+.0%} from here")
    if not parts:
        return "Found no failed check to attack. That is a reason to look harder, not to relax.", None, []
    return "Case against: " + "; ".join(parts) + ".", None, failed[:4]


@agent("A102")
def source_audit(desk: Desk) -> Result:
    """Recompute every simple ratio from its inputs instead of trusting the stored value."""
    tested = wrong = 0
    for fact in desk.book.facts.values():
        if (
            len(fact.inputs) == 2
            and fact.formula.count("/") == 1
            and fact.unit in ("ratio", "x")
            and " - 1" not in fact.formula
            and "tax" not in fact.formula
        ):
            top, bottom = (desk.book.facts.get(i) for i in fact.inputs)
            if top and bottom and bottom.value:
                tested += 1
                wrong += abs(top.value / bottom.value - fact.value) > 1e-9 * max(1.0, abs(fact.value))
    return f"Recomputed {tested} ratios from their inputs; {wrong} differ.", NEGATIVE if wrong else None, []


@agent("A015")
def secretary(desk: Desk) -> Result:
    votes = tally(desk)
    split = [f.role for f in desk.findings.values() if f.stance == NEGATIVE]
    tail = f" Dissent from: {', '.join(split[:4])}." if split and votes[POSITIVE] else ""
    return f"Votes: {votes[POSITIVE]} positive, {votes[NEUTRAL]} neutral, {votes[NEGATIVE]} negative.{tail}", None, []


@agent("A011")
def cio(desk: Desk) -> Result:
    grade, passed, known = quality(desk)
    return f"{summary_line(desk)} {passed} of {known} business checks pass." if known else summary_line(desk), None, []


# --- roll-ups used by the report --------------------------------------------


def tally(desk: Desk) -> dict[str, int]:
    counts = {POSITIVE: 0, NEUTRAL: 0, NEGATIVE: 0}
    for finding in desk.findings.values():
        if finding.stance:
            counts[finding.stance] += 1
    return counts


PRICE_CHECKS = (
    "Price",
    "Loses under",
    "Free cash flow yield",
    "The price's",
    "Under 75%",
    "Worth something",
    "Assumed margin",
)


def quality(desk: Desk) -> tuple[str, int, int]:
    """Business quality from the distinct council checks that do not depend on price."""
    unique: dict[str, Check] = {}
    for finding in desk.findings.values():
        for check in finding.checks:
            if check.passed is not None and not check.label.startswith(PRICE_CHECKS):
                unique.setdefault(check.label, check)
    known, passed = len(unique), sum(bool(c.passed) for c in unique.values())
    if known < 5:
        return "UNRATED", passed, known
    share = passed / known
    return "STRONG" if share >= 0.75 else "WEAK" if share <= 0.45 else "MIXED", passed, known


def summary_line(desk: Desk) -> str:
    grade, _, _ = quality(desk)
    business = {
        "STRONG": "Strong business",
        "MIXED": "Mixed business",
        "WEAK": "Weak business",
        "UNRATED": "Not enough data to grade the business",
    }[grade]
    where = position(desk.valuation)
    price = {
        "NO VALUATION": "no valuation possible",
        "ADD A PRICE": "add a price to judge value",
        "BELOW THE BEAR CASE": "priced below even the bear case",
        "BELOW BASE VALUE": "priced below base value",
        "NEAR BASE VALUE": "priced near base value",
        "ABOVE BASE VALUE": "priced above base value",
        "ABOVE THE BULL CASE": "priced above even the bull case",
    }[where]
    return f"{business}, {price}."
