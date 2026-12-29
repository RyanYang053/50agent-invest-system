<h1 align="center">Atlas</h1>

<p align="center">
  <b>What does a share price have to believe?</b><br>
  50 research agents read a company's SEC filings, value it, and trace every number to its source.
</p>

<p align="center">
  <a href="https://github.com/RyanYang053/50agent-invest-system/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/RyanYang053/50agent-invest-system/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-3776AB">
  <img alt="No required dependencies" src="https://img.shields.io/badge/dependencies-none-27845d">
</p>

<p align="center">
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a> · <a href="docs/how-it-works.md">How it works</a> · <a href="docs/extending.md">Extend it</a> · <a href="docs/agents.md">The 50 agents</a>
</p>

<p align="center">
  <img src="docs/assets/sliders.gif" width="860" alt="Tesla at an example price of $430: moving the margin and growth sliders shows what would have to happen for the price to make sense">
</p>
<p align="center"><sub>Tesla's real filings at an example price of $430. On its record alone the model says $25. Drag the sliders to see what you would have to believe.</sub></p>

## Try it now

No account, no API key, no network after install. This opens a full report on NVIDIA from bundled SEC filings:

```bash
uvx --from git+https://github.com/RyanYang053/50agent-invest-system atlas demo --open
```

<details><summary>Without uv</summary>

```bash
pip install git+https://github.com/RyanYang053/50agent-invest-system
atlas demo --open
```

</details>

For any other US company, tell it your email once. SEC requires one from every program that downloads filings; there is no key and no cost.

```bash
atlas setup
atlas research COST --price 940 --open
```

## What you get

### A price turned into a claim you can argue with

Most tools give you a target price. Atlas also runs the model backwards: *at $180, NVIDIA's price assumes revenue grows 11.0% a year for ten years. It grew 66.9% a year over the last five.* Then it lets you change the assumptions.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/report-dark.png">
  <img src="docs/assets/report-light.png" alt="Top of the NVIDIA report: verdict, implied growth, value range and sliders">
</picture>

### A lie detector for financial figures

Paste what a chatbot, an article or a post says about a company. Atlas compares each figure with the 10-K:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/check-dark.png">
  <img src="docs/assets/check-light.png" alt="A paragraph about Apple with two wrong figures struck out and corrected from the filing">
</picture>

```bash
atlas check AAPL "Revenue was \$450B in fiscal 2025"     # exits with 1 when a figure is wrong
```

It would rather say *not checked* than call a correct number wrong.

### Fifty agents that know when to stay quiet

Each agent is a role with a fixed method: accounting forensics, moat, capital allocation, reverse DCF, five investor checklists, a red team. In a normal report about 25 have something to say, 3 refuse by design, and the rest tell you what data they are missing.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/desk-dark.png">
  <img src="docs/assets/desk-light.png" alt="The 50 agents in ten teams, coloured by vote, with the accounting forensics analyst selected">
</picture>

### Model-written memos that cannot slip in a number

Add `--model` and up to 14 agents also write memos. Every claim must cite facts from the filings. Code, not another model, then strikes out any claim with a number its sources do not contain, and shows you what it struck.

```bash
atlas research NVDA --price 180 --model anthropic      # or openai, gemini, deepseek, openrouter, groq
atlas research NVDA --price 180 --model ollama:qwen3   # fully local
```

## Use it inside Claude, Cursor and other AI tools

Atlas is an MCP server, so your assistant can look figures up and check its own draft before it answers.

**Claude Code**, with the research skill included:

```text
/plugin install atlas --marketplace RyanYang053/50agent-invest-system
```

**Claude Desktop, Cursor and others:** add this to the MCP settings.

```json
{
  "mcpServers": {
    "atlas": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/RyanYang053/50agent-invest-system", "atlas", "mcp"],
      "env": { "SEC_USER_AGENT": "you@example.com" }
    }
  }
}
```

Then ask: *"Is Costco's price reasonable? Check your numbers with Atlas."*

## Commands

| Command | What it does |
| --- | --- |
| `atlas demo` | Full report from bundled filings, offline |
| `atlas research TICKER` | Report on one company: `--price` or `--quote`, `--open`, `--html`, `--md`, `--json`, `--asof`, `--model` |
| `atlas check TICKER "text"` | Check figures in a text against filings |
| `atlas compare AAPL=270 NVDA=180` | Companies side by side |
| `atlas web` | All of this in your browser, on your computer only |
| `atlas agents A033` | What an agent does |
| `atlas mcp` | Serve the tools to an AI assistant |
| `atlas lab` | Specialist tools: macro data, model training, risk studies, paper account |

## How it differs

| | Typical "AI analyst" | Atlas |
| --- | --- | --- |
| Who does the maths | The language model | Tested Python. A model is optional and only writes |
| A made-up figure | You find out later | Struck out, with the reason shown |
| Sources | Sometimes a link | Every number has an ID, a formula or a filing link |
| Not enough data | Answers anyway | Says what is missing |
| Trading | Often connected | No order code in the research desk |

## Know the limits

- The three cases are mechanical starting points built from past figures, not forecasts. Nothing here has been shown to beat the market.
- US companies that file 10-Ks. Banks, insurers and property companies get no valuation; foreign companies that report under IFRS are refused.
- The fact checker reads English and covers annual and trailing-year figures, not quarters or segments. It cannot judge reasoning.
- Company tags vary, so check a surprising figure against the linked filing.

More in [How it works](docs/how-it-works.md).

## Make it yours

The desk is plain Python on the standard library. An agent is one function:

```python
@agent("A034")
def capital_allocation(desk: Desk) -> Result | None:
    shares = desk.fact("share_change", "latest")
    if not shares:
        return None                                  # no data: the agent says so
    stance = POSITIVE if shares.value < -0.01 else NEUTRAL
    return f"Share count changed {shares.text()}.", stance, [shares]
```

Fork it, change what your analysts care about, restyle the report in one CSS file, or point it at your own model server. [Extend it](docs/extending.md) shows how, and [good first contributions](.github/CONTRIBUTING.md#good-first-contributions) lists where help is welcome.

If Atlas caught a wrong number for you, a star helps the next person find it.

## License

[MIT](LICENSE). Some bundled reference documents keep their own licenses, listed in [LICENSING.md](LICENSING.md). Filing data comes from SEC EDGAR.

**Atlas is research and educational software, not investment advice.** It does not recommend buying or selling anything. You are responsible for your own decisions.
