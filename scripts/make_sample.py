"""Trim a full SEC companyfacts file to the tags Atlas reads, keeping SEC's own format.

    python scripts/make_sample.py CIK0000320193.json AAPL src/atlas_pro/desk/samples/AAPL.json.gz

Used to refresh the bundled samples, so the demo and tests run offline on real filings.
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

from atlas_pro.desk.facts import ANNUAL_FORMS, BALANCES, FINANCIAL_SIGNS, FLOWS, QUARTER_FORMS, SHARES

KEEP = (
    {tag for _, tags in (*FLOWS.values(), *BALANCES.values()) for tag in tags}
    | set(SHARES)
    | {tag for tag, _, _ in FINANCIAL_SIGNS}
    | {"EarningsPerShareDiluted"}
)
COVER = {"EntityCommonStockSharesOutstanding", "EntityPublicFloat"}
FIELDS = ("start", "end", "val", "accn", "form", "filed", "fy")


def trim(full: dict, since: str = "2014-06-01") -> dict:
    facts: dict = {}
    for taxonomy, wanted in (("dei", COVER), ("us-gaap", KEEP)):
        for tag, body in full["facts"].get(taxonomy, {}).items():
            if tag not in wanted:
                continue
            units = {}
            for unit, rows in body["units"].items():
                kept = [
                    {k: r[k] for k in FIELDS if k in r}
                    for r in rows
                    if r["end"] >= since and r["form"] in ANNUAL_FORMS + QUARTER_FORMS
                ]
                if kept:
                    units[unit] = kept
            if units:
                facts.setdefault(taxonomy, {})[tag] = {"units": units}
    return {"cik": full["cik"], "entityName": full["entityName"], "facts": facts}


if __name__ == "__main__":
    source, ticker, target = sys.argv[1:4]
    result = trim(json.loads(Path(source).read_text(encoding="utf-8")))
    result["ticker"] = ticker
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(result, separators=(",", ":")).encode()
    Path(target).write_bytes(gzip.compress(raw, 9, mtime=0))
    print(f"{ticker}: {Path(target).stat().st_size / 1024:.0f} KB")
