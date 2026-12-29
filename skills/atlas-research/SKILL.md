---
name: atlas-research
description: Research a US-listed company from its SEC filings, value it, see what growth its share price implies, compare companies, or fact-check financial figures in a text. Use when the user asks about a stock, a company's financials or valuation, whether a share price makes sense, or whether numbers about a company are right.
---

# Atlas research desk

Use the `atlas` MCP tools. They read SEC filings and return numbers with sources. If the tools are missing, run the same things with the `atlas` command (`atlas research`, `atlas check`, `atlas compare`).

## Which tool

| The user wants | Tool |
| --- | --- |
| A view on one company | `research_company` with `ticker` and, if known, `price` |
| To know what the price assumes | `research_company` with `price`; read the implied growth |
| Two or more companies side by side | `compare_companies` |
| To check figures in an article, a post or your own draft | `fact_check` |
| A valuation on their own assumptions | `dcf` |

Ask for the share price, or find it with a tool you have, before judging value. Without a price the desk reports the business only.

## How to answer

1. Lead with the answer in one sentence: business quality, and where the price sits against the three cases.
2. Say what growth the price implies and what the company has actually achieved.
3. Give the strongest argument against that view. The red team finding is a start.
4. Name the assumption that matters most, and what would change the conclusion.
5. Link filings for the figures you quote. `detail: "full"` returns the links.

Before you state a figure from memory, run your draft through `fact_check` and fix what it marks wrong.

## Limits to respect

- The model cases are mechanical starting points built from past figures, not forecasts. Say so.
- Banks, insurers, property companies, loss-making companies and foreign filers are refused or partly covered. Pass the refusal on instead of filling the gap with a guess.
- Do not turn the result into a recommendation to buy or sell. Atlas has no way to trade, and that is intended.
