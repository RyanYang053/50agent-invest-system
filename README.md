<p align="center">
  <img src="docs/assets/banner.svg" alt="Atlas Investment OS — 50 specialist roles • Evidence-first research • Human control" width="100%">
</p>

<h1 align="center">Atlas Investment OS</h1>

<p align="center">
  <b>An open-source investment research desk with 50 specialist AI roles, where every number is reproducible, every claim cites its source, and nothing can place a trade.</b>
</p>

<p align="center">
  <a href="https://github.com/RyanYang053/50agent-invest-system/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/RyanYang053/50agent-invest-system/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/RyanYang053/50agent-invest-system/releases/latest"><img src="https://img.shields.io/github/v/release/RyanYang053/50agent-invest-system?sort=semver" alt="Latest release"></a>
  <a href="https://ryanyang053.github.io/50agent-invest-system/"><img src="https://img.shields.io/badge/live%20demo-open-0969da" alt="Live demo"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <img alt="Python 3.11 to 3.13" src="https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB">
  <img alt="Runs offline" src="https://img.shields.io/badge/runs-offline%20by%20default-27845d">
  <img alt="Live orders disabled" src="https://img.shields.io/badge/live%20orders-impossible-555">
  <a href="https://github.com/astral-sh/ruff"><img alt="Ruff" src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json"></a>
  <a href="https://github.com/RyanYang053/50agent-invest-system/stargazers"><img alt="Stars" src="https://img.shields.io/github/stars/RyanYang053/50agent-invest-system?style=flat"></a>
</p>

<p align="center">
  <a href="https://ryanyang053.github.io/50agent-invest-system/"><b>Live demo</b></a> ·
  <a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a> ·
  <a href="#quick-start-60-seconds">Quick start</a> ·
  <a href="docs/ROLE_CATALOG.md">50 roles</a> ·
  <a href="#commands">Commands</a> ·
  <a href="FAQ.md">FAQ</a> ·
  <a href="ROADMAP.md">Roadmap</a>
</p>

<p align="center"><sub><b><a href="https://ryanyang053.github.io/50agent-invest-system/">Open the live demo</a></b>: a static page built from synthetic data by the real engine (<code>scripts/build_pages_site.py</code>). No account, no API keys, no server.</sub></p>

---

Most "AI hedge fund" projects let a language model pick stocks and hope for the best. Atlas does the opposite. Language models write **memos that must cite retrieved documents**, while valuation, risk and statistics are **deterministic Python** you can test. Every path to an order is **blocked by design**.

It is built for:

- **Self-directed investors and students** who want institutional-style research workflows (DCF, scenario analysis, risk limits, overfitting checks) they can read and run.
- **Quant and ML engineers** who want a guarded harness for LLM research agents: citation checks, budgets, role scopes and fail-closed defaults.
- **Researchers** who need point-in-time evidence handling and reproducible backtests without look-ahead bias.

## Quick start (60 seconds)

```bash
git clone https://github.com/RyanYang053/50agent-invest-system.git
cd 50agent-invest-system
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -e .
atlas-demo
```

No API keys, broker account or network access needed. `atlas-demo` runs the real engines on fictional inputs:

```text
ATLAS INVESTMENT OS: OFFLINE GUIDED TOUR
Network calls: 0 | LLM calls: 0 | Broker calls: 0

1) Valuation desk: FCFF DCF on fictional ACME (quote $22.00)
   Fair value today   bear $13.17 | base $24.25 | bull $35.43
   Reverse DCF: the $22 price implies 3.94% constant revenue growth
   Decision: WAIT (unvalidated future probabilities and full portfolio risk review required)

2) Portfolio and risk desk: shadow review of a fictional cash account
   95% CVaR (daily) 2.09% | worst stress loss 32.4% | turnover 22.7%
   Result: BLOCK -> limits breached: max_correlated_cluster_weight, max_single_stock_weight, max_stress_loss

3) Quant desk: 12-period self-financing replay with 10 bp costs
   Total return 7.8% vs benchmark 23.3%, costs $547.33, max drawdown 1.5%

4) Audit desk: is the edge real or luck?
   Pick the best of 20 backtested variants. Does it survive multiple-testing checks?
   All noise:      deflated Sharpe prob 0.54, overfitting prob (CSCV) 0.53
   One real edge:  deflated Sharpe prob 0.95, overfitting prob (CSCV) 0.00

5) CIO desk: role-scoped LLM memo with a mock model
   Cited a retrieved document   -> UNVERIFIED_RESEARCH_MEMO, can_trade=False
   Cited a made-up source       -> MODEL_OUTPUT_REJECTED (hallucinated citations are rejected)
```

Want a shareable page? `atlas-demo --html atlas-tour.html` writes a self-contained report, and `atlas-demo --json` prints the full machine-readable result. For the longer report with the 50-role manifest and integration checks, install the test extras and run `python scripts/demo.py --output atlas-demo.html`.

## Why Atlas is different

| | Typical LLM trading bot | Atlas |
| --- | --- | --- |
| Who does the maths | The model | Tested Python (DCF, Kelly, CVaR, deflated Sharpe, PBO) |
| Hallucinated sources | Passed through | Memo rejected unless every claim cites a retrieved document |
| Backtest honesty | Best run reported | Point-in-time checks, costs, deflated Sharpe and CSCV overfitting probability |
| Orders | Often live | No live order path; paper pilot is separate, disarmed and operator-only |
| Private data | Sent to the model | Role data scopes; private and local roles are blocked from cloud model calls |
| Without keys | Breaks | Runs fully offline on fixtures |

The finance maths is cross-checked against closed forms in [`tests/test_finance_crosscheck.py`](tests/test_finance_crosscheck.py), for example Gordon growth for the DCF, the binary Kelly formula, and Bailey and López de Prado's deflated Sharpe ratio.

## How it works

```mermaid
flowchart LR
  subgraph Evidence
    SEC[SEC filings] --> IDX[Point-in-time index]
    FRED[FRED / BLS macro] --> IDX
    PX[Daily prices] --> IDX
  end
  IDX --> ROLES[50 specialist roles<br/>10 teams]
  ROLES -->|cited memo| CHECK{Citation and<br/>schema check}
  ROLES -->|inputs| CALC[Deterministic engines<br/>valuation · risk · quant]
  CHECK --> CIO[CIO synthesis]
  CALC --> CIO
  CIO --> GATE{Policy and<br/>risk gate}
  GATE -->|always| OUT[Research report<br/>or WAIT]
  GATE -.->|never| BROKER[(Live broker)]
  HUMAN[Human operator] -.-> PAPER[Separate paper pilot]
```

The 50 roles are registered specialists with their own scope, tools, budget and deliverable. They are not 50 always-on chatbots: 19 are purely deterministic, and the rest call a model only when an operator enables paid inference for a run.

| Team | Example roles |
| --- | --- |
| CIO & Governance | CIO Orchestrator, Evidence Quality Controller |
| Financial Data Intelligence | SEC & XBRL Normalizer, Cross-Provider Reconciler |
| Fundamental Research | Competitive Moat Analyst, Accounting Forensics Analyst |
| Valuation Research | Institutional FCFF DCF Analyst, Reverse DCF Analyst |
| Investor Wisdom Council | Buffett-Graham Quality Value, Munger Inversion and Bias |
| Macro & Market Intelligence | Rates & Credit Conditions, Market Regime Classifier |
| Quantitative Research | ML Feature and Leakage Auditor, Walk-Forward Backtest Auditor |
| Portfolio and Risk | VaR CVaR Tail-Risk Engine, Robust Kelly Position Sizing |
| Trade Operations | Order Proposal Composer, Execution Authorization Gateway |
| Independent Audit and Learning | Bear Case Red Team, Forecast Calibration Engine |

See the [complete role catalog](docs/ROLE_CATALOG.md), or run `atlas-employee A011` to see one role's capability pack.

## Commands

| Command | What it does | Needs keys? |
| --- | --- | --- |
| `atlas-demo` | Offline guided tour of every desk | No |
| `atlas-core catalog --roles "config/50 agent manifest.json"` | List the 50 roles and their contracts | No |
| `atlas-core readiness` | Show which data and model credentials are configured (never prints values) | No |
| `atlas-employee A011` | Show a role's skills, inputs and deliverable | No |
| `atlas-quant --demo` | Rolling model training on fixture data | No |
| `atlas-public-audit` | Re-run the public acceptance checks | No |
| `python -m atlas_pro.paper_replay` | Replay the paper pilot on fixtures | No |
| `atlas-core refresh-macro --network ...` | Pull fresh macro series from FRED and BLS | `FRED_API_KEY` |
| `atlas-core screen-research --network ...` | Screen a universe from SEC filings | `SEC_USER_AGENT` |
| `atlas-core run-role A011 --paid-models ...` | Run one role with a real model, within a budget | Provider key |

Every command has `--help`, which lists the required paths for the network commands. There are 26 commands in total; see `pyproject.toml` and the [engineering reference](ENGINEERING.md).

## Using real data and models

Everything above runs offline. To use live public data or a model provider, copy [`.env.example`](.env.example) to `.env`, fill in only the keys you need, and load it with `set -a; . ./.env; set +a`. Then `atlas-core readiness` shows what is configured.

| Provider | Used for | Variable |
| --- | --- | --- |
| SEC EDGAR | Filings | `SEC_USER_AGENT` |
| FRED | Macro series | `FRED_API_KEY` |
| Tiingo, Alpaca market data | Daily prices | `TIINGO_API_KEY`, `ALPACA_API_KEY` |
| Anthropic, OpenAI, Google, DeepSeek | Role memos | `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY` |

Paid model calls stay off unless you pass `--paid-models` with a budget, every call is budgeted before it is made, and the reply is accepted only if it matches the memo schema and cites retrieved documents.

## Safety model

- **No live trading.** All 50 roles have `can_place_live_orders: false`, and every result carries `can_trade: false`. The optional Alpaca paper pilot is a separate command, disarmed by default.
- **Fail closed.** Missing evidence, stale data, unknown permissions or a failed check returns `WAIT` or `BLOCK`, never a guess.
- **Source text is data, not instructions.** Retrieved documents are passed to models as untrusted evidence, and tool calls in model replies are rejected.
- **Secrets stay out.** Keys come only from the environment, are never logged, and `.env` is git-ignored. See [SECURITY.md](SECURITY.md).

## Development

```bash
pip install -e '.[market_calendar,test,quant,ml]'
python -m pytest -q          # about 1,000 tests, offline, under a minute
ruff check .                 # lint
pre-commit install           # optional: run ruff and file checks on each commit
```

CI runs the suite on Python 3.11, 3.12 and 3.13, plus optional-dependency and sandbox jobs. See [CONTRIBUTING.md](CONTRIBUTING.md) for the workflow and good first issues.

## Documentation

| Topic | Read |
| --- | --- |
| Architecture and operations | [Architecture and Operations](docs/Architecture%20and%20Operations.md) |
| What has been verified | [Current Verification Report](docs/Current%20Verification%20Report.md) |
| Roles | [Role catalog](docs/ROLE_CATALOG.md) · [Capability packs](docs/0.18.0%20Employee%20Capability%20Packs.md) |
| Paper pilot | [Paper Pilot Runbook](docs/0.5.0%20Paper%20Pilot%20Runbook.md) |
| Full technical reference | [ENGINEERING.md](ENGINEERING.md) |
| Plans and limits | [Roadmap](ROADMAP.md) · [Vision](VISION.md) · [FAQ](FAQ.md) |
| Changes | [Changelog](CHANGELOG.md) |
| Citing Atlas | [CITATION.cff](CITATION.cff) |

## Related projects

- [IBKR Agent Harness](https://github.com/RyanYang053/IBKR-Agent-harness): a local-first Python and MCP toolkit for Interactive Brokers portfolio research with human approval.
- [IBKR Portfolio Analyzer](https://github.com/RyanYang053/ibkr-portfolio-analyzer): local-first desktop analytics for holdings, performance and risk.

These are separate projects, not an integrated deployment.

## Contributing

Bug reports, synthetic fixtures, new tests and clearer output are all welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md). If Atlas helps you, a star helps other people find it.

## License

[MIT](LICENSE). Bundled third-party reference documents keep their own licenses; see [LICENSING.md](LICENSING.md).

## Disclaimer

Atlas is research and educational software. It is not financial, investment, tax or legal advice, and its outputs are not recommendations to buy or sell any security. Synthetic and fixture results say nothing about future returns. You are responsible for your own decisions.
