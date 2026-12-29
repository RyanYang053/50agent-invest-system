"""The fact checker. The worst failure is calling a correct number wrong, so most cases guard that."""

import pytest

from atlas_pro.desk.checker import check_claim, check_text, find_numbers
from atlas_pro.desk.facts import Fact, build_book
from atlas_pro.desk.metrics import add_metrics
from atlas_pro.desk.sources import load_sample


@pytest.fixture(scope="module")
def apple():
    return add_metrics(build_book(load_sample("AAPL"), ticker="AAPL", cutoff="2026-12-01"))


def verdicts(text, book):
    return [(v.number.text, v.status, v.fact.id if v.fact else None) for v in check_text(text, book)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Revenue was $416.2 billion in fiscal 2025.", [("$416.2 billion", "ok", "revenue.FY2025")]),
        (
            "Revenue rose from $383 billion in 2023 to $391 billion in 2024.",
            [("$383 billion", "ok", "revenue.FY2023"), ("$391 billion", "ok", "revenue.FY2024")],
        ),
        ("Net sales fell 2.8% in 2023.", [("2.8%", "ok", "revenue_growth.FY2023")]),
        ("Apple generated $112 billion in net income in FY2025.", [("$112 billion", "ok", "net_income.FY2025")]),
        (
            "**Revenue:** $416.2B (+6.4% YoY)",
            [("$416.2B", "ok", "revenue.FY2025"), ("+6.4%", "ok", "revenue_growth.FY2025")],
        ),
        ("| Gross profit | $195.2B |", [("$195.2B", "ok", "gross_profit.FY2025")]),
        ("Diluted EPS was $7.46 in FY2025.", [("$7.46", "ok", "eps_diluted.FY2025")]),
        ("Free cash flow was roughly $100 billion in 2025.", [("$100 billion", "ok", "free_cash_flow.FY2025")]),
        ("Revenue was $420B in 2025.", [("$420B", "close", "revenue.FY2025")]),
        ("Revenue was $450B in 2025.", [("$450B", "wrong", "revenue.FY2025")]),
        ("Operating margin was 35% in 2025.", [("35%", "wrong", "operating_margin.FY2025")]),
        # The year carries over to the next sentence.
        (
            "Revenue was $416B in fiscal 2025. Net income was $105 billion.",
            [("$416B", "ok", "revenue.FY2025"), ("$105 billion", "wrong", "net_income.FY2025")],
        ),
    ],
)
def test_statements(text, expected, apple):
    assert verdicts(text, apple) == expected


@pytest.mark.parametrize(
    "text",
    [
        "iPhone revenue was $209 billion.",
        "In Q4 revenue was $102.5B.",
        "Analysts expect revenue of $500 billion.",
        "Apple's market cap is $3.5 trillion.",
        "Revenue was strong and the company holds $50 billion in cash.",
        "Return on equity was 171%.",
        "Gross margin improved 90 basis points.",
        "It returned over $106 billion to shareholders.",
        "Revenue was $108.2 billion in 2011.",
        "The stock trades at 34.1x earnings.",
        "Revenue grew at a CAGR of 12%.",
    ],
)
def test_anything_uncertain_is_unchecked_not_wrong(text, apple):
    assert {status for _, status, _ in verdicts(text, apple)} == {"unchecked"}


@pytest.mark.parametrize(
    "text",
    [
        "Filed the 10-K on October 31, 2025.",
        "FY2025 was the 48th year.",
        "It has 9 of 9 signals over 10 years.",
        "See A011 and Q3.",
        "",
    ],
)
def test_names_dates_and_counts_are_not_quantities(text):
    assert find_numbers(text) == []


def test_written_precision_decides_what_matches():
    fact = [Fact("revenue.FY1", "Revenue", 416.161e9, "USD", "FY1", source="x")]
    for text, status in (
        ("$416B", "ok"),
        ("$416.2B", "ok"),
        ("$416.16 billion", "ok"),
        ("$416,161 million", "ok"),
        ("$417B", "wrong"),
        ("$416.3B", "wrong"),
        ("416%", "wrong"),
    ):
        assert [v.status for v in check_claim(text, fact)] == [status], text


def test_claims_get_no_benefit_of_the_doubt(apple):
    facts = [apple.facts["revenue.FY2025"], apple.facts["revenue_growth.FY2023"]]
    assert all(
        v.status == "ok" for v in check_claim("Revenue was $416.16B after shrinking 2.8% two years before.", facts)
    )
    assert [v.status for v in check_claim("Net income was $112.01B.", facts)] == ["wrong"]


def test_positions_point_at_the_number():
    text = "It made US$1.5 billion, or -$2.25 a share."
    assert [text[n.start : n.end] for n in find_numbers(text)] == ["US$1.5 billion", "-$2.25"]
    assert [n.value for n in find_numbers(text)] == [1.5e9, -2.25]


def test_long_text_is_checked_quickly(apple):
    import time

    text = "Revenue was $416.2 billion in 2025 and net income was $112 billion " * 150
    start = time.perf_counter()
    assert len(check_text(text, apple)) == 300
    assert time.perf_counter() - start < 5
