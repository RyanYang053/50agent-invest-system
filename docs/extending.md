# Extend it

The desk is about 2,500 lines of plain Python with no framework and no runtime dependency for reports. Most additions are one function.

```bash
git clone https://github.com/<you>/50agent-invest-system.git && cd 50agent-invest-system
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
pytest -q tests/test_desk_*.py      # a few seconds
atlas demo --open
```

## Change what an agent thinks

Open [`agents.py`](../src/atlas_pro/desk/agents.py) and find the agent by ID. This is the whole of "Revenue and Unit Economics":

```python
@agent("A032")
def growth(desk: Desk) -> Result | None:
    recent, long = desk.fact("revenue_growth"), desk.fact("revenue_cagr_5y", "latest")
    if not recent or not long:
        return None  # not enough data: the agent says so
    ...
    return headline, stance, [recent, long]  # the facts become clickable sources
```

Return a headline, a stance (`POSITIVE`, `NEUTRAL`, `NEGATIVE` or `None` for no vote) and the facts you used. Checklists use `_check()`:

```python
_check(desk, "Return on capital of 15% or more", "roic_avg", lambda x: x >= 0.15, "latest")
```

Two agents still have no rule of their own: A103 Causal Bias and Confounding, and A105 Skill Improvement Researcher. They are good first contributions.

## Add a metric

Derive it in [`metrics.py`](../src/atlas_pro/desk/metrics.py). It gets an ID, a source trail, a place in the fact table and the model's fact sheet for free:

```python
_ratio(book, "rd_ratio", "R&D / revenue", "research_development", "revenue", period)
```

To read a new line from the filings, add its SEC tags to `FLOWS` or `BALANCES` in [`facts.py`](../src/atlas_pro/desk/facts.py).

## Teach the fact checker a phrase

Add a pattern and a fact name to `METRICS` in [`checker.py`](../src/atlas_pro/desk/checker.py), and a sentence to `tests/test_desk_checker.py`. Calling a correct number wrong is the worst mistake it can make, so add a case for that too.

## Use another model

Any OpenAI-compatible server works without code:

```bash
export ATLAS_BASE_URL=http://localhost:1234/v1     # LM Studio, vLLM, llama.cpp, a company gateway
atlas research NVDA --price 180 --model custom:my-model
```

To add a named provider, add one line to `PROVIDERS` in [`llm.py`](../src/atlas_pro/desk/llm.py).

## Change the look

[`web/report.css`](../src/atlas_pro/desk/web/report.css) and [`web/report.js`](../src/atlas_pro/desk/web/report.js) style every report. Colours are variables at the top. The page must stay self-contained: its security policy blocks outside resources.

## Use it from Python

```python
from atlas_pro.desk.report import research, to_dict

report = research("NVDA", sample=True, price=180)
report.desk.valuation.implied_growth  # 0.11
report.desk.book.fact("revenue").text()  # '$302.97B'
to_dict(report)  # everything, ready for JSON
```
