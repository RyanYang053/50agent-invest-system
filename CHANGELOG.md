# Changelog

## Unreleased — public launch preparation

- Added `atlas-demo`, an offline guided tour that runs the valuation, risk, backtest, overfitting-audit and model-memo engines on synthetic inputs, with `--html` and `--json` output.
- Fixed `scripts/demo.py` failing with `FileExistsError` when the report file already existed; the report now also opens with the guided tour.
- Model memos wrapped in a single Markdown code fence are now accepted (the schema and citation checks are unchanged), and rejected replies carry a readable `detail` code such as `MODEL_OUTPUT_TRUNCATED` or `MODEL_REFUSED`.
- Added independent cross-checks of DCF, reverse DCF, Kelly sizing, expected shortfall, self-financing rebalancing, Sharpe, information ratio, drawdown, deflated Sharpe and PBO, plus tests for the tour, memo parsing and documentation links.
- Added Ruff configuration and a lint CI job, a pre-commit configuration, `.env.example`, package metadata and a `dev` extra; removed unused imports.
- Rewrote the README around the 60-second offline quick start.
- Released under the MIT License; bundled third-party reference documents keep their own licenses.
- Reorganized the README around a first-use workflow; retained the previous reference in ENGINEERING.md.
- Added a synthetic HTML preview, automated regression coverage, and CI-generated preview artifacts.
- Added project identity artwork, documentation navigation, FAQ, roadmap, citation metadata and community templates.

This entry describes changes in the launch branch. It is not a tagged release. Historical technical changes are documented in [ENGINEERING.md](ENGINEERING.md).
