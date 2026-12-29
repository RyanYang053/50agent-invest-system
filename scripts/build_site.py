"""Build the public demo site: one real report per bundled sample, plus a fact-check example.

    python scripts/build_site.py _site

Everything is static and made from the SEC data in this repository. Share prices
are example inputs, are labelled as such, and can be changed on the page.
"""

from __future__ import annotations

import sys
from pathlib import Path

from atlas_pro.desk.agents import summary_line
from atlas_pro.desk.checker import check_text
from atlas_pro.desk.html import REPO, check_section, esc, page, render_html
from atlas_pro.desk.report import DISCLAIMER, price_story, research
from atlas_pro.desk.server import EXAMPLE

PRICES = {"NVDA": 180, "TSLA": 430, "AAPL": 270, "GOOGL": 300, "MA": 560, "ELF": 80}


def build(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    reports = {
        t: research(t, sample=True, price=p, price_source="example price, not a quote") for t, p in PRICES.items()
    }
    written = []
    for ticker, report in reports.items():
        written.append(folder / f"{ticker.lower()}.html")
        written[-1].write_text(render_html(report, home="index.html"), encoding="utf-8")
    rows = "".join(
        f'<article class="memo"><div><h3><a href="{t.lower()}.html">{esc(r.desk.book.name)}</a></h3><div class="soft small">{t} at an example price of ${PRICES[t]}</div></div>'
        f'<div><p class="head"><a href="{t.lower()}.html">{esc(summary_line(r.desk))}</a></p><p>{esc(price_story(r.desk))}</p></div></article>'
        for t, r in reports.items()
    )
    apple = reports["AAPL"]
    body = (
        f'<header class="top"><b>Atlas</b><a class="push" href="{REPO}">Source code</a></header><main>'
        '<div class="lead"><p class="say">What does the price have to believe?</p><p class="story">Fifty research agents read a company\u2019s SEC filings, value it, and work out what growth its share price assumes. '
        "Every number traces back to a filing. Open a report and move the sliders.</p></div>"
        f'<section><h2>Six real companies</h2><p class="intro">Built from SEC filings. Prices are examples, not quotes: type today\u2019s price into any report.</p><div class="memos">{rows}</div></section>'
        + check_section(apple, EXAMPLE, check_text(EXAMPLE, apple.desk.book)).replace("<h2>", "<h2>Fact check: ", 1)
        + f'</main><footer><p>{esc(DISCLAIMER)}</p><p>Run it on any US company: <a href="{REPO}">{REPO.removeprefix("https://")}</a></p></footer>'
    )
    written.append(folder / "index.html")
    written[-1].write_text(page("Atlas: what does the price have to believe?", body), encoding="utf-8")
    (folder / ".nojekyll").touch()
    return written


if __name__ == "__main__":
    for path in build(Path(sys.argv[1] if len(sys.argv) > 1 else "_site")):
        print(path)
