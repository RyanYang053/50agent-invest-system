# Changelog

## 0.21.0 — unreleased

One command, real companies, and memos anyone can run.

### Added

- `atlas research TICKER`: SEC filings to a full report. Ten years of history plus trailing twelve months, three-case DCF, reverse DCF, Piotroski, Altman and Beneish scores, and a finding from each of the 50 agents. Output as text, Markdown, JSON or an interactive HTML file.
- `atlas check TICKER "text"`: compares the figures in any text with the filings.
- `--model`: memos from Anthropic, OpenAI, Gemini, DeepSeek, OpenRouter, Groq, Ollama or any OpenAI-compatible server. Claims with unsupported numbers are struck out and shown.
- `atlas compare`, `atlas web` (local browser interface), `atlas mcp` (Model Context Protocol server) and a Claude Code plugin.
- `atlas demo`: a complete report from bundled SEC data for six companies, with no network.
- A static demo site built from the same data.

### Changed

- **Breaking:** the 26 `atlas-*` commands are now one. The old tools are under `atlas lab`, for example `atlas-core readiness` is `atlas lab core readiness`. `atlas-demo` is `atlas tour`. `python -m atlas_pro.<module>` still works.
- **Breaking:** the files in `config/` moved into the package at `src/atlas_pro/config/` and lost the spaces in their names, so an installed copy finds them.
- **Breaking:** `cryptography` is no longer a required dependency. Install `[lab]` for the specialist tools.
- Documentation is reorganized: guides in `docs/`, version records in `docs/lab/`, community files in `.github/`.
- The code base is formatted with `ruff format`.

### Fixed

- `python -m atlas_pro` failed outside a source checkout because its configuration was not installed.
- The README said a role could be run with a model by adding a provider key. That route also needs an independently signed role review, so it returned `NO_CURRENT_CERTIFIED_MODEL` for everyone else. `atlas research --model` now does what was described; the certified route is unchanged under `atlas lab core`.

### Removed

- `atlas_policy_router`, an early prototype that nothing used. Its safety checks on the agent roster are kept as tests.
- `scripts/demo.py` and `scripts/render_preview.py`, replaced by `scripts/build_site.py`.

## 0.18.0 — public launch preparation

- Added `atlas-demo`, an offline guided tour that runs the valuation, risk, backtest, overfitting-audit and model-memo engines on synthetic inputs, with `--html` and `--json` output.
- Fixed `scripts/demo.py` failing with `FileExistsError` when the report file already existed; the report now also opens with the guided tour.
- Model memos wrapped in a single Markdown code fence are now accepted (the schema and citation checks are unchanged), and rejected replies carry a readable `detail` code such as `MODEL_OUTPUT_TRUNCATED` or `MODEL_REFUSED`.
- Added independent cross-checks of DCF, reverse DCF, Kelly sizing, expected shortfall, self-financing rebalancing, Sharpe, information ratio, drawdown, deflated Sharpe and PBO, plus tests for the tour, memo parsing and documentation links.
- Added Ruff configuration and a lint CI job, a pre-commit configuration, `.env.example`, package metadata and a `dev` extra; removed unused imports.
- Rewrote the README around the 60-second offline quick start.
- Released under the MIT License; bundled third-party reference documents keep their own licenses.
- Reorganized the README around a first-use workflow; retained the previous reference as an engineering history.
- Added a synthetic HTML preview, automated regression coverage, and CI-generated preview artifacts.
- Added project identity artwork, documentation navigation, FAQ, roadmap, citation metadata and community templates.

Earlier technical changes are recorded in [docs/lab/history.md](docs/lab/history.md).
