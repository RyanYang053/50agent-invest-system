# How it works

```mermaid
flowchart LR
  SEC[SEC company facts] --> BOOK[Fact book<br/>every number has an ID and a source]
  BOOK --> METRICS[Ratios and<br/>forensic scores]
  METRICS --> VALUE[Three-case DCF<br/>and reverse DCF]
  VALUE --> AGENTS[50 agents<br/>fixed rules, 5 states]
  BOOK --> SHEET[Fact sheet] --> MODEL[Optional model memos] --> GATE{Fact checker}
  GATE -->|numbers match| REPORT[Report]
  GATE -->|no match| STRUCK[Struck out,<br/>shown with the reason]
  AGENTS --> REPORT
  STRUCK --> REPORT
```

The rule behind the design: code does the maths, models only write, and code checks what they wrote.

## Where the numbers come from

Atlas downloads one file per company from SEC EDGAR, the *company facts* a company tagged in its own 10-K and 10-Q filings. [`facts.py`](../src/atlas_pro/desk/facts.py) turns it into a book of facts with IDs such as `revenue.FY2025`.

- The newest filing wins, so restatements replace the original figure.
- **Trailing twelve months** is the last fiscal year, plus this year to date, minus the same months last year.
- `--asof 2023-06-01` hides everything filed after that day. That is what an investor could have known.
- Missing lines stay missing and are listed as data gaps. Debt is the exception: with no debt tag at all it is shown as zero, and the fact says so.

## How the valuation works

[`valuation.py`](../src/atlas_pro/desk/valuation.py) builds ten years of free cash flow to the firm in three cases. Defaults come from the company's own record:

| Assumption | Base case |
| --- | --- |
| Growth in year 1 | Median of current growth, 3-year and 5-year growth, held between -5% and 35%, fading to 2.5% by year 10 |
| Operating margin in year 10 | Halfway between today's margin and the five-year average |
| Capital expenditure | Settles over five years from today's rate to depreciation plus what growth needs. A report warns when today's rate is far above that |
| Cost of capital | 9%, or 10% when operating profit is under $1B or covers interest less than four times |
| Tax | Median effective rate of three years, held between 10% and 30% |

Bear and bull shift growth by 40% of itself (at least three points) and move the margin and long-run growth. Stock pay counts as a cost, because operating income is after it.

The **reverse DCF** asks the opposite question: which constant growth rate makes the base case equal the share price? That turns a price into something you can disagree with.

These are mechanical starting points. A 9% cost of capital is a convention, not a fact about the company, and a young fast grower is not described by its past. Change the assumptions with the sliders, or with `--growth`, `--margin` and `--wacc`.

No valuation is given when it would mislead: banks, insurers and property companies, and companies that lose money on operations unless you supply a margin.

## How agents decide

Each agent is a short function in [`agents.py`](../src/atlas_pro/desk/agents.py) that reads the book and returns a finding with the facts it used. Scores follow the published originals: Piotroski (2000), Altman's Z'' (1995) and Beneish (1999). The five investor checklists are fixed rules inspired by public writing. They are not the opinions of the people named.

Votes are counted, not weighted. They are a summary of rules, not a probability.

## How model memos are checked

With `--model`, analysts get the fact sheet and must answer in JSON, citing fact IDs on every claim. [`llm.py`](../src/atlas_pro/desk/llm.py) strikes a claim that:

- cites nothing, or a fact that does not exist
- contains a number that none of its cited facts have, at the precision written
- recommends a trade

The CIO then writes from surviving claims only. Struck claims stay in the report. The model receives the fact sheet and nothing else: figures from public filings, values derived from them, and the share price you entered.

What the check cannot do: judge whether the reasoning is sound, or catch a false statement without a number.

## How `atlas check` reads free text

[`checker.py`](../src/atlas_pro/desk/checker.py) finds each number, works out which metric and year it is about, and compares it with the book. `$416B` matches a filed $416.16B; `$420B` is reported as close; `$450B` is wrong. When the sentence is about a quarter, a segment, a forecast or a figure whose definition varies, the number is marked *not checked*. It reads English only.

## Known limits

- US-GAAP filers only. Companies that report under IFRS are refused.
- Company tags vary. A figure under an unusual tag can be missed; the report links the filing so you can check.
- Minority interests, preferred stock, pensions, leases and equity stakes are not adjusted for.
- History is as reported, so per-share figures before a stock split are not restated.
- Atlas has not been shown to beat the market, and nothing here measures that.
