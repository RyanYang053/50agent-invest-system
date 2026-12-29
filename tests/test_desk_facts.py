"""Reading SEC data: checked against figures printed in the companies' own 10-Ks."""

import copy
import gzip
import json
from pathlib import Path

import pytest

from atlas_pro.desk.facts import UnsupportedCompany, build_book, format_value
from atlas_pro.desk.metrics import add_metrics
from atlas_pro.desk.sources import load_sample, samples

NOW = "2026-12-01"


def fixture(name):
    return json.loads(gzip.decompress((Path(__file__).parent / "fixtures" / f"{name}.json.gz").read_bytes()))


SNOW = fixture("SNOW")


def book(ticker, cutoff=NOW):
    return add_metrics(build_book(load_sample(ticker), ticker=ticker, cutoff=cutoff))


@pytest.mark.parametrize(
    ("ticker", "fact", "millions"),
    [
        ("AAPL", "revenue.FY2025", 416_161),
        ("AAPL", "net_income.FY2025", 112_010),
        ("AAPL", "gross_profit.FY2025", 195_201),
        ("AAPL", "operating_cash_flow.FY2025", 111_482),
        ("AAPL", "revenue.FY2024", 391_035),
        ("NVDA", "revenue.FY2025", 130_497),
        ("NVDA", "net_income.FY2025", 72_880),
        ("TSLA", "revenue.FY2023", 96_773),
        ("GOOGL", "revenue.FY2024", 350_018),
        # Mastercard also tags revenue before rebates; the income statement shows the net figure.
        ("MA", "revenue.FY2020", 15_301),
    ],
)
def test_figures_match_the_10k(ticker, fact, millions):
    assert book(ticker).facts[fact].value == pytest.approx(millions * 1e6, rel=1e-6)


def test_every_reported_fact_links_to_a_filing_and_every_derived_fact_has_a_formula():
    for ticker in samples():
        b = book(ticker)
        for fact in b.facts.values():
            if fact.derived:
                assert fact.formula, fact.id
            else:
                assert fact.accession and b.filing_url(fact.accession).startswith(
                    "https://www.sec.gov/Archives/edgar/data/"
                )
            assert all(i in b.facts for i in fact.inputs), fact.id


def test_trailing_year_is_last_year_plus_this_year_to_date_minus_last_year_to_date():
    b, rows = (
        book("AAPL"),
        load_sample("AAPL")["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"],
    )
    pick = lambda start, end: max(
        (r for r in rows if r.get("start") == start and r["end"] == end), key=lambda r: r["filed"]
    )["val"]  # noqa: E731
    expected = 416_161e6 + pick("2025-09-28", "2026-06-27") - pick("2024-09-29", "2025-06-28")
    assert b.current == "TTM" and b.value("revenue") == expected
    assert b.fact("revenue").end == "2026-06-27"


def test_cutoff_hides_everything_filed_later():
    past = book("AAPL", "2023-06-01")
    assert past.years[-1] == "FY2022"
    assert all(f.filed <= "2023-06-01" for f in past.reported())
    assert past.latest_filing["filed"] <= "2023-06-01"


def test_restated_values_replace_the_original():
    data = copy.deepcopy(load_sample("AAPL"))
    rows = data["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"]
    row = next(r for r in rows if r["end"] == "2025-09-27" and r["form"] == "10-K")
    rows.append({**row, "val": 1e11, "form": "10-K/A", "filed": "2025-12-01", "accn": "0000320193-25-999999"})
    assert build_book(data, cutoff=NOW).value("net_income", "FY2025") == 1e11
    assert build_book(data, cutoff="2025-11-15").value("net_income", "FY2025") == 112_010e6


def test_convertible_notes_count_as_debt():
    b = build_book(SNOW, ticker="SNOW", cutoff=NOW)
    assert b.value("total_debt") == pytest.approx(2_273.6e6, rel=1e-3)


def test_a_company_without_debt_tags_says_so_instead_of_hiding_it():
    data = copy.deepcopy(SNOW)
    for tag in [t for t in data["facts"]["us-gaap"] if "Debt" in t and "Securities" not in t]:
        del data["facts"]["us-gaap"][tag]
    b = build_book(data, cutoff=NOW)
    assert b.value("total_debt") == 0 and "No debt tag" in b.fact("total_debt").note
    assert any("understated" in gap for gap in b.gaps)


def test_stale_cover_page_share_counts_are_ignored():
    # Mastercard and Alphabet stopped reporting one total; the last MA value is from 2010.
    assert book("MA").fact("shares_outstanding", "latest") is None
    assert book("GOOGL").value("valuation_shares", "latest") > 12e9


def test_share_change_uses_years_restated_together_so_a_split_cannot_distort_it():
    assert -0.05 < book("NVDA").value("share_change", "latest") < 0.05  # ten-for-one split in 2024


@pytest.mark.parametrize("facts", [{"ifrs-full": {"Revenue": {}}}, {}, {"us-gaap": {"Assets": {"units": {}}}}])
def test_unreadable_companies_are_refused_with_a_reason(facts):
    with pytest.raises(UnsupportedCompany, match="Foreign Co"):
        build_book({"cik": 1, "entityName": "Foreign Co", "facts": facts}, cutoff=NOW)


def test_malformed_rows_are_skipped():
    data = copy.deepcopy(load_sample("AAPL"))
    rows = data["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"]
    rows += [
        {"form": "10-K"},
        {"form": "10-K", "val": None, "end": "2025-09-27", "filed": "2026-01-01"},
        {"form": "10-K", "val": True, "end": "2025-09-27", "filed": "2026-01-01"},
    ]
    assert build_book(data, cutoff=NOW).value("net_income", "FY2025") == 112_010e6


@pytest.mark.parametrize(
    ("value", "unit", "text"),
    [
        (416_161e6, "USD", "$416.16B"),
        (-2.5e6, "USD", "-$2.50M"),
        (0.4691, "ratio", "46.9%"),
        (7.456, "USD/share", "$7.46"),
        (0, "USD", "$0"),
        (None, "USD", "n/a"),
        (3.0, "score", "3"),
    ],
)
def test_formatting(value, unit, text):
    assert format_value(value, unit) == text


def test_scores_match_hand_calculation():
    b = book("AAPL")
    v = lambda name: b.value(name, "FY2025")  # noqa: E731
    z = 6.56 * (v("current_assets") - v("current_liabilities")) / v("assets") + 3.26 * v("retained_earnings") / v(
        "assets"
    )
    z += 6.72 * v("operating_income") / v("assets") + 1.05 * v("equity") / v("liabilities")
    assert v("altman_z") == pytest.approx(z)
    assert v("roic") == pytest.approx(133_050e6 * (1 - 20_719 / 132_729) / (73_733e6 + 98_657e6), rel=1e-3)
    assert 0 <= v("piotroski") <= 9


def test_a_missing_year_is_not_bridged_by_the_growth_maths():
    data = copy.deepcopy(load_sample("AAPL"))
    for tag in data["facts"]["us-gaap"].values():
        for unit, rows in tag["units"].items():
            tag["units"][unit] = [r for r in rows if not (r["end"] == "2023-09-30" and r["form"].startswith("10-K"))]
    b = add_metrics(build_book(data, cutoff=NOW))
    assert "FY2023" not in b.years
    assert "revenue_growth.FY2024" not in b.facts and "revenue_growth.FY2025" in b.facts
    assert "revenue_cagr_3y.latest" not in b.facts


def test_a_tag_switch_between_10k_and_10q_still_gives_a_trailing_year():
    data = copy.deepcopy(load_sample("AAPL"))
    gaap = data["facts"]["us-gaap"]
    rows = gaap["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"]
    gaap["Revenues"] = {"units": {"USD": [r for r in rows if r["form"] == "10-K"]}}
    assert build_book(data, cutoff=NOW).value("revenue") == book("AAPL").value("revenue")


@pytest.mark.parametrize(("deposits", "financial"), [(1e9, False), (300e9, True)])
def test_only_weighty_deposits_make_a_bank(deposits, financial):
    data = copy.deepcopy(load_sample("AAPL"))
    row = {"end": "2025-09-27", "val": deposits, "form": "10-K", "filed": "2025-10-31", "accn": "x"}
    data["facts"]["us-gaap"]["Deposits"] = {"units": {"USD": [row]}}
    assert build_book(data, cutoff=NOW).financial is financial


def test_fiscal_years_carry_the_companys_own_names():
    # Home Depot calls the year to 1 February 2026 fiscal 2025; NVIDIA calls the year to 25 January 2026 fiscal 2026.
    home, nvidia = build_book(fixture("HD"), cutoff=NOW), book("NVDA")
    assert home.fact("revenue", "FY2025").end == "2026-02-01" and home.years[-1] == "FY2025"
    assert home.value("revenue", "FY2025") == 164_683e6
    assert nvidia.fact("revenue", "FY2026").end == "2026-01-25"
    assert home.years == [f"FY{y}" for y in range(2016, 2026)]


def test_debt_survives_a_change_of_tags_between_filings():
    b = build_book(fixture("ORCL"), cutoff=NOW)
    assert b.current == "TTM" and b.value("total_debt") > 120e9


def test_debt_missing_from_the_quarter_is_carried_forward_not_zero():
    data = fixture("ORCL")
    for tag in ("LongTermNotesAndLoans", "NotesPayableCurrent"):
        del data["facts"]["us-gaap"][tag]
    b = build_book(data, cutoff=NOW)
    assert b.value("total_debt") == b.value("total_debt", "FY2026") > 120e9
    assert any("latest quarter tags no debt" in gap for gap in b.gaps)
