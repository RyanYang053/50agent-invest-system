# Contributing

Small, focused pull requests are easiest to accept. [Extend it](../docs/extending.md) shows where things are.

## Set up

```bash
git clone https://github.com/<you>/50agent-invest-system.git && cd 50agent-invest-system
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e '.[dev]'
```

## Before you open a pull request

```bash
ruff check . && ruff format --check .
pytest -q -n auto                 # offline, under a minute
atlas demo                        # must still work
python scripts/agent_catalog.py   # only if you changed an agent
```

Say what you ran and what happened.

## Good first contributions

- Try a company you know. If a figure differs from the 10-K, open an issue with the ticker, the line and the filing.
- Add a sentence the fact checker gets wrong to `tests/test_desk_checker.py`, and fix it.
- Give A103 or A105 a rule.
- Make an error message clearer.

## Ground rules

- A new number needs a source or a formula. A new formula needs a test against an independent calculation or a printed filing.
- Missing data is reported, never guessed.
- No live orders, and nothing that lets a model trade or change policy. `can_trade` stays false.
- No real statements, account numbers, keys or private data, in code, tests or issues.
- The desk (`src/atlas_pro/desk`) stays free of required dependencies. Discuss new ones first.

Report vulnerabilities as described in [SECURITY.md](SECURITY.md).
