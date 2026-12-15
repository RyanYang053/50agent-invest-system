# Contributing to Atlas Investment OS

Bug reports, focused pull requests, documentation and reproducible examples are welcome.

## Set up

```bash
git clone https://github.com/<you>/50agent-invest-system.git
cd 50agent-invest-system
python -m venv .venv && source .venv/bin/activate
pip install -e '.[market_calendar,test,quant,ml,dev]'
pre-commit install            # optional: ruff and file checks on every commit
```

## Before you open a pull request

```bash
python -m pytest -q           # offline, under a minute
ruff check .
atlas-demo                    # the guided tour must still exit 0
```

Include the commands you ran and their actual results in the pull request description.

## Ground rules

- Use synthetic data only. Never commit real statements, account identifiers, credentials or private databases.
- Keep the safety properties: no live order path, `can_trade` stays `False`, missing evidence returns `WAIT` or `BLOCK`.
- Finance maths changes need a test that checks the result against an independent calculation (see `tests/test_finance_crosscheck.py`).
- Model-facing changes must keep the memo schema and citation checks in `src/atlas_pro/runtime.py`.
- Discuss new dependencies and data licensing in an issue first.

## Good first contributions

- Install on a clean machine or OS and report what was confusing.
- Add an edge-case regression test or a synthetic fixture.
- Make an error message or a command's output easier to understand.
- Translate or tighten documentation.

See [SECURITY.md](SECURITY.md) for reporting vulnerabilities privately.
