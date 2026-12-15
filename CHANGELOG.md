# Changelog

## 1.0.0 — 2026-12-15

First tagged release (previous internal versions went up to 0.18.0). See [the release notes](docs/releases/v1.0.0.md) for what is and isn't verified.

- Added a live demo page on GitHub Pages, built by `scripts/build_pages_site.py` from the offline guided tour: valuation, risk, backtest, overfitting audit, the CIO memo and the 50-role catalogue. It is static HTML with no scripts; the build fails if the tour makes any network, model or broker call, or if any role can change policy or place live orders.
- `pages-demo.yml` publishes that page from `main`; `public-demo.yml` also builds it on every pull request; `release-assets.yml` attaches the wheel, sdist and a zipped copy of the demo site to each published release.
- Added release and live-demo badges to both READMEs.
- Version `0.18.0` → `1.0.0`; development status Alpha → Beta.

### Public launch preparation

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

Historical technical changes are documented in [ENGINEERING.md](ENGINEERING.md).
