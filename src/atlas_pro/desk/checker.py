"""Compare numbers in text with the numbers in SEC filings.

Two uses:

* :func:`check_text` reads free text, such as an answer pasted from a chatbot,
  works out which metric each number is about, and compares it with the book.
* :func:`check_claim` is stricter. It is the gate for model-written memos: every
  number must match a fact the model cited, or the claim is thrown out.

A number passes when it equals the filed value at the precision it was written
with: "$416B" matches $416.16B, "$420B" does not.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .facts import Fact, FactBook, format_value

SCALES = {
    "trillion": 1e12, "tn": 1e12, "t": 1e12,
    "billion": 1e9, "bn": 1e9, "b": 1e9,
    "million": 1e6, "mn": 1e6, "m": 1e6,
    "thousand": 1e3, "k": 1e3,
}  # fmt: skip
NUMBER = re.compile(
    r"(?<![\w.,/-])(?P<sign>[-\u2212+])?\s?(?P<money>US\$|\$)?\s?(?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(?P<unit>%|percentage points?|percent|per cent|basis points|bps|trillion|billion|million|thousand|times|tn|bn|mn|[TtBbMmKkx\u00d7])(?![A-Za-z0-9]))?"
    r"(?![\w-]*[A-Za-z])",
)
LOOSE = re.compile(
    r"\b(about|around|roughly|approximately|approx\.?|nearly|almost|over|more than|under|less than|close to|some)\s*$|~\s*$",
    re.I,
)
GROWTH = r"grew|grow|grown|growth|growing|rose|risen|increased?|increase of|up|climbed|jumped|expanded|fell|fallen|declined?|decreased?|down|dropped|shrank|slipped|YoY|year[- ]over[- ]year"
# Longest names first, so "free cash flow margin" is not read as "free cash flow".
# An empty name marks a term that is recognised but not checked, so its number is
# not mistaken for a neighbouring metric.
METRICS: list[tuple[str, str]] = [
    (r"earnings per share|\bEPS\b", "eps_diluted"),
    (
        r"market cap(?:itali[sz]ation)?|market value|valuation|valued at|enterprise value|(?:share|stock) price|trad(?:es?|ing) at|"
        r"P/E|price[- ]to[- ]\w+|EBITDA(?: margins?)?|net cash|net debt|working capital|cash and \w+|goodwill|backlog|tax rate|book value",
        "",
    ),
    (r"free[- ]cash[- ]flow margin|FCF margin", "fcf_margin"),
    (r"free[- ]cash[- ]flow yield|FCF yield", "fcf_yield"),
    (r"free[- ]cash[- ]flows?|\bFCF\b", "free_cash_flow"),
    (r"operating cash[- ]flows?|cash (?:flow )?from operations|\bOCF\b", "operating_cash_flow"),
    (r"gross margins?|gross profit margins?", "gross_margin"),
    (r"operating margins?|EBIT margins?", "operating_margin"),
    (r"net (?:profit |income )?margins?|profit margins?", "net_margin"),
    (r"gross profits?", "gross_profit"),
    (r"operating (?:income|profits?|earnings)|\bEBIT\b", "operating_income"),
    (r"net (?:income|profits?|earnings)|\bprofits?\b|\bearnings\b", "net_income"),
    (r"revenue growth|sales growth", "revenue_growth"),
    (r"cost of (?:revenue|sales|goods sold)|\bCOGS\b", "cost_of_revenue"),
    (r"revenues?|net sales|\bsales\b|top line|turnover", "revenue"),
    (r"R&D|research and development", "research_development"),
    (r"SG&A", "sga"),
    (r"stock[- ]based compensation|share[- ]based compensation|\bSBC\b", "stock_compensation"),
    (r"buybacks?|share repurchases?|repurchased|bought back", "buybacks"),
    (r"interest expense", "interest_expense"),
    (r"depreciation(?: and amorti[sz]ation)?|D&A", "depreciation"),
    (r"income tax(?:es)?(?: expense)?", "income_tax"),
    (r"dividends?", "dividends"),
    (r"capital expenditures?|cap(?:ital )?ex\b|capital spending", "capex"),
    (r"total debt|\bdebt\b|borrowings", "total_debt"),
    (r"total assets", "assets"),
    (r"total liabilities", "liabilities"),
    (r"(?:shareholders'?|stockholders'?|shareholders\u2019) equity", "equity"),
    (r"return on equity|\bROE\b", "roe"),
    (r"return on (?:invested )?capital|\bROIC\b", "roic"),
    (r"current ratio", "current_ratio"),
    (r"inventor(?:y|ies)", "inventory"),
    (r"\bcash\b", ""),
    (r"diluted shares|shares outstanding|share count", "diluted_shares"),
]
# Textbooks disagree on these, so a mismatch is a different definition, not an error.
VARIES = {"roe", "roic", "total_debt", "current_ratio", "diluted_shares"}
COMPARES = re.compile(r"\b(from|versus|vs|compared|against|to|up|down|than|or|(?:19|20)\d\d)\b", re.I)
FOLLOWS = re.compile(r"\s*(?:(?:in|of|worth of|as)\s+)?(?:(?:annual|total|its|their|diluted|net)\s+)*", re.I)
OUT_OF_SCOPE = re.compile(
    r"\b(quarter|quarterly|Q[1-4]|[1-4]Q|first half|second half|guidance|guided|forecasts?|expects?|expected|estimates?|consensus|target|will|"
    r"segment|iPhone|services|cloud|data cent(?:er|re)s?|automotive|advertising|per employee|market share|CAGR|annualized|since)\b",
    re.I,
)
YEAR = re.compile(r"\b(?:FY|fiscal(?: year)? |calendar )?((?:19|20)\d\d)\b", re.I)
TRAILING = re.compile(r"\b(TTM|LTM|trailing|last twelve months|past twelve months|last 12 months)\b", re.I)


@dataclass(frozen=True)
class Number:
    """One number found in text, normalised to base units."""

    text: str
    start: int
    end: int
    value: float
    kind: str  # money, percent, change (basis points), multiple, plain
    step: float  # size of the last written digit, in base units
    loose: bool = False


@dataclass(frozen=True)
class Verdict:
    number: Number
    status: str  # ok, close, wrong, unchecked
    fact: Fact | None = None
    reason: str = ""

    @property
    def filed(self) -> str:
        return "" if self.fact is None else format_value(self.fact.value, self.fact.unit)


def find_numbers(text: str) -> list[Number]:
    """Numbers that state a quantity. Years, dates, form names and list counts are left out."""
    found = []
    for match in NUMBER.finditer(text):
        digits, unit = match["digits"], (match["unit"] or "").lower()
        decimals = len(digits.partition(".")[2])
        value, step = float(digits.replace(",", "")), 10.0**-decimals
        if unit in ("%", "percent", "per cent", "percentage point", "percentage points"):
            kind, scale = "percent", 0.01
        elif unit in ("bps", "basis points"):
            kind, scale = "change", 0.0001
        elif unit in ("x", "\u00d7", "times"):
            kind, scale = "multiple", 1.0
        elif unit in SCALES:
            kind, scale = "money" if match["money"] else "plain", SCALES[unit]
        elif match["money"]:
            kind, scale = "money", 1.0
        elif decimals or "," in digits:
            kind, scale = "plain", 1.0
        else:
            continue  # a bare whole number is a year, a day, a count or a name
        negative = match["sign"] in ("-", "\u2212")
        found.append(
            Number(
                match.group().strip(),
                match.start() + len(match.group()) - len(match.group().lstrip()),
                match.end(),
                (-value if negative else value) * scale,
                kind,
                step * scale,
                bool(LOOSE.search(text[: match.start()])),
            )
        )
    return found


def _kinds(fact: Fact) -> tuple[str, ...]:
    return {
        "USD": ("money", "plain"), "USD/share": ("money", "plain"), "shares": ("plain",),
        "ratio": ("percent",), "x": ("multiple", "plain"), "score": ("plain", "multiple"),
    }[fact.unit]  # fmt: skip


def _distance(number: Number, fact: Fact) -> tuple[bool, float]:
    """Is it equal at written precision, and how far off is it relatively? Sign may be in the words."""
    gap = min(abs(number.value - fact.value), abs(abs(number.value) - abs(fact.value)))
    size = max(abs(fact.value), 1e-12)
    room = number.step * 0.505 if not number.loose else max(number.step * 0.505, size * 0.03)
    return gap <= room, gap / size


def matches(number: Number, facts: Iterable[Fact]) -> Fact | None:
    """The closest fact that the number states correctly, or None."""
    best, nearest = None, float("inf")
    for fact in facts:
        if number.kind in _kinds(fact):
            equal, gap = _distance(number, fact)
            if equal and gap < nearest:
                best, nearest = fact, gap
    return best


def check_claim(text: str, cited: list[Fact]) -> list[Verdict]:
    """Every number must match a cited fact. There is no benefit of the doubt."""
    result = []
    for number in find_numbers(text):
        fact = matches(number, cited)
        result.append(
            Verdict(number, "ok", fact) if fact else Verdict(number, "wrong", None, "matches none of the cited facts")
        )
    return result


def _sentences(text: str) -> list[tuple[int, str]]:
    pieces, start = [], 0
    for match in re.finditer(r"(?<=[.!?;])(?<!\bvs\.)(?<!approx\.)(?<!\bInc\.)(?<!\bU\.S\.)(?<!\bCo\.)\s+|\n+", text):
        pieces.append((start, text[start : match.start()]))
        start = match.end()
    pieces.append((start, text[start:]))
    return [(at, piece) for at, piece in pieces if piece.strip()]


Mention = tuple[str, int, int]  # metric name, start, end


def _mentions(sentence: str) -> list[Mention]:
    """Metrics named in a sentence. Longer names win over the shorter names inside them."""
    found: list[Mention] = []
    for pattern, name in METRICS:
        for match in re.finditer(pattern, sentence, re.I):
            if not any(match.start() < end and start < match.end() for _, start, end in found):
                found.append((name, *match.span()))
    return found


def _metric_near(sentence: str, mentions: list[Mention], at: int, until: int) -> Mention | None:
    """The metric named closest before the number, or directly after it as in "$112B in net income"."""
    best, nearest = None, 91
    for mention in mentions:
        _, start, end = mention
        if end <= at:
            gap = at - end
        elif start >= until and start - until < nearest and FOLLOWS.fullmatch(sentence, until, start):
            gap = start - until
        else:
            continue
        if gap < nearest:
            best, nearest = mention, gap
    return best


def check_text(text: str, book: FactBook) -> list[Verdict]:
    """Best-effort check of free text. Anything ambiguous is reported as unchecked, not as wrong."""
    result, everything = [], find_numbers(text)
    topic = ""  # the year the text was last talking about, used when a sentence names none
    for offset, sentence in _sentences(text):
        numbers = [n for n in everything if offset <= n.start < offset + len(sentence)]
        named = [f"FY{y}" for y in YEAR.findall(sentence)]
        mentions = _mentions(sentence) if numbers else []
        for number in numbers:
            result.append(_check_one(sentence, offset, number, numbers, mentions, set(named), topic, book))
        topic = named[-1] if named else topic
    return result


def _check_one(
    sentence: str,
    offset: int,
    number: Number,
    others: list[Number],
    mentions: list[Mention],
    years: set[str],
    topic: str,
    book: FactBook,
) -> Verdict:
    if OUT_OF_SCOPE.search(sentence):
        return Verdict(number, "unchecked", None, "is about a quarter, a segment, a forecast or a longer trend")
    if number.kind == "change":
        return Verdict(number, "unchecked", None, "is a change in basis points")
    at = number.start - offset
    near = _metric_near(sentence, mentions, at, number.end - offset)
    if near is None:
        return Verdict(number, "unchecked", None, "no known metric is named next to it")
    name, start, end = near
    if not name:
        return Verdict(number, "unchecked", None, "is a figure this check does not track")
    earlier = [n for n in others if end <= n.start - offset < at]
    signed = number.text[0] in "+-\u2212"
    if earlier and not signed and not COMPARES.search(sentence[earlier[-1].end - offset : at]):
        return Verdict(number, "unchecked", None, "could belong to more than one metric")
    if number.kind == "percent" and name == "revenue":
        between = sentence[min(end, at) : max(start, at)] + sentence[at : at + 25]
        if re.search(rf"\b({GROWTH})\b", between, re.I) and not re.search(
            r"\bof (?:total )?(?:revenue|sales)\b", sentence[at:], re.I
        ):
            name = "revenue_growth"
    if number.kind == "percent" and name in (
        "free_cash_flow",
        "operating_income",
        "net_income",
        "gross_profit",
        "revenue",
        "capex",
        "stock_compensation",
    ):
        return Verdict(number, "unchecked", None, "is a rate this check does not track")
    known = [f for f in book.facts.values() if f.id.split(".")[0] == name and number.kind in _kinds(f)]
    if not known:
        return Verdict(number, "unchecked", None, "the filings used here do not report it")
    # Match the year that is named. With several years in one sentence, any of them may be meant.
    wanted = [f for f in known if f.period in years]
    if years and not wanted:
        return Verdict(number, "unchecked", None, "that year is outside the data used here")
    if TRAILING.search(sentence):
        wanted = [f for f in known if f.period == "TTM"] or known
    pool = wanted or known
    if hit := matches(number, pool):
        return Verdict(number, "ok", hit)
    # Without a year any year was accepted above. Now pick the one to show as the filed value.
    if wanted:
        reference = min(wanted, key=lambda f: _distance(number, f)[1])
    else:
        reference = next((f for f in known if f.period == topic), None) or book.fact(name) or known[-1]
    off = _distance(number, reference)[1]
    if off <= 0.02:
        return Verdict(number, "close", reference, "within 2% of the filing")
    if name in VARIES:
        return Verdict(
            number,
            "unchecked",
            reference,
            f"definitions vary; Atlas computes {format_value(reference.value, reference.unit)}",
        )
    return Verdict(number, "wrong", reference)
