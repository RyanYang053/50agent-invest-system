"""Valuation and agents: internal consistency, refusals and honest wording."""

import gzip
import json
from pathlib import Path

import pytest

from atlas_pro.desk.agents import RULES, quality, roster, run_agents, tally
from atlas_pro.desk.compare import compare, render_compare
from atlas_pro.desk.facts import build_book
from atlas_pro.desk.metrics import add_metrics
from atlas_pro.desk.report import Report, render_markdown, render_text, research, to_dict
from atlas_pro.desk.sources import SourceError, load_sample, samples
from atlas_pro.desk.valuation import Price, position, value_company
from atlas_pro.research import dcf

NOW = "2026-12-01"


def book(ticker):
    return add_metrics(build_book(load_sample(ticker), ticker=ticker, cutoff=NOW))


@pytest.mark.parametrize("ticker", samples())
def test_cases_are_ordered_and_the_implied_growth_reproduces_the_price(ticker):
    base = value_company(book(ticker)).values["base"]
    v = value_company(book(ticker), Price(base * 0.9, "test"))
    assert 0 < v.values["bear"] < v.values["base"] < v.values["bull"]
    if v.implied_growth is None:
        assert v.implied_note
        return
    s, years = v.shared, v.shared["years"]
    line = lambda a, b, n=years: [a + (b - a) * i / (n - 1) for i in range(n)]  # noqa: E731
    again = dcf(
        revenue=s["revenue"], growth=[v.implied_growth] * years, margin=line(s["first_year_margin"], v.drivers["base"]["final_margin"]), tax=s["tax"],
        da_rate=[s["da_rate"]] * years, capex_rate=line(s["capex_first"], s["capex_final"], 5) + [s["capex_final"]] * 5, nwc_rate=[s["nwc_rate"]] * years, wacc=s["wacc"],
        terminal_growth=v.drivers["base"]["terminal_growth"], net_debt=s["net_debt"], diluted_shares=s["diluted_shares"],
    )  # fmt: skip
    assert again["value_per_share"] == pytest.approx(base * 0.9, rel=1e-6)


def test_no_price_means_no_verdict_and_no_multiples():
    b = book("AAPL")
    v = value_company(b)
    assert position(v) == "ADD A PRICE" and v.implied_growth is None
    assert not {"pe.latest", "fcf_yield.latest", "market_cap.latest"} & set(b.facts)


def test_losses_withhold_the_dcf_until_the_user_supplies_a_margin():
    data = json.loads(gzip.decompress((Path(__file__).parent / "fixtures" / "SNOW.json.gz").read_bytes()))
    b = add_metrics(build_book(data, ticker="SNOW", cutoff=NOW))
    refused = value_company(b, Price(200, "test"))
    assert not refused.ok and "--margin" in refused.withheld and position(refused) == "NO VALUATION"
    desk = run_agents(b, refused)
    assert "withheld" in desk.findings["A041"].headline
    assert value_company(b, Price(200, "test"), margin=0.25).ok


def fixture(name):
    raw = gzip.decompress((Path(__file__).parent / "fixtures" / f"{name}.json.gz").read_bytes())
    return add_metrics(build_book(json.loads(raw), ticker=name, cutoff=NOW))


def test_a_building_boom_is_flagged():
    b = fixture("ORCL")
    v = value_company(b, Price(200, "test"))
    assert "far above" in v.caution and v.values["base"] > 0
    assert "Caution" in run_agents(b, v).findings["A041"].headline
    assert not value_company(book("AAPL")).caution


def test_a_real_bank():
    b = fixture("C")
    v = value_company(b, Price(115, "test"))
    assert b.financial and not v.ok
    assert not any(i.startswith("free_cash_flow") for i in b.facts)
    desk = run_agents(b, v)
    # Methods made for industrial companies stay silent instead of voting against every bank.
    for agent_id in ("A033", "A035", "A051", "A052", "A055"):
        assert desk.findings[agent_id].stance is None and "does not suit a bank" in desk.findings[agent_id].headline
    assert desk.findings["A034"].stance == "positive" and quality(desk)[0] == "UNRATED"
    assert "Return on equity" in render_text(Report(desk, "test", NOW))


def test_banks_are_not_valued_with_an_industrial_model():
    data = load_sample("AAPL")
    data["facts"]["us-gaap"]["Deposits"] = {
        "units": {"USD": [{"end": "2025-09-27", "val": 3e11, "form": "10-K", "filed": "2025-10-31", "accn": "x"}]}
    }
    v = value_company(add_metrics(build_book(data, cutoff=NOW)), Price(100, "test"))
    assert not v.ok and "Banks" in v.withheld


def test_overrides_are_used_and_disclosed():
    b = book("AAPL")
    low, high = value_company(b, wacc=0.12), value_company(b, wacc=0.08)
    assert low.values["base"] < high.values["base"] and low.shared["overridden"] == ["wacc"]


def test_unexplainable_prices_are_reported_as_such():
    v = value_company(book("TSLA"), Price(430, "test"))
    assert v.implied_growth is None and v.implied_note.startswith("No growth rate")


@pytest.mark.parametrize("ticker", samples())
def test_all_fifty_agents_answer_and_cite_real_facts(ticker):
    b = book(ticker)
    desk = run_agents(b, value_company(b, Price(100, "test")))
    assert list(desk.findings) == [p["id"] for p in roster()] and len(desk.findings) == 50
    for f in desk.findings.values():
        assert (
            f.status in {"done", "model", "input", "refused"}
            and f.headline
            and "None" not in f.headline
            and "nan" not in f.headline
        )
        assert all(e in b.facts for e in f.evidence), (f.agent_id, f.evidence)
        assert f.stance is None or f.status == "done"
    assert sum(tally(desk).values()) >= 8 and quality(desk)[0] != "UNRATED"


def test_trading_agents_always_refuse():
    desk = research("AAPL", sample=True, price=100, asof=NOW).desk
    assert {f.agent_id for f in desk.findings.values() if f.status == "refused"} == {"A083", "A091", "A095"}


def test_rules_only_exist_for_real_agents():
    assert set(RULES) <= {p["id"] for p in roster()}


def test_text_markdown_and_json_agree():
    report = research("NVDA", sample=True, price=180, asof=NOW)
    data = to_dict(report)
    json.dumps(data, allow_nan=False)
    assert (
        data["can_trade"] is False
        and data["summary"] in render_text(report)
        and data["summary"] in render_markdown(report)
    )
    assert "\x1b[" not in render_text(report) and "\x1b[" in render_text(report, color=True)
    assert "Not investment advice" in render_text(report)


def test_compare():
    reports = compare([("AAPL", 270.0), ("NVDA", None)], sample=True)
    text = render_compare(reports)
    assert "AAPL" in text and "above the bull case" in text and "add a price" in text
    assert render_compare(reports, markdown=True).startswith("| | AAPL | NVDA |")
    with pytest.raises(SourceError, match="ZZZZ"):
        compare([("AAPL", None), ("ZZZZ", None)], sample=True)
    with pytest.raises(SourceError):
        compare([("AAPL", None)], sample=True)
