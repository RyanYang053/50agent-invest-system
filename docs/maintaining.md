# Maintaining

## Release

1. Update `CHANGELOG.md` and the version in `pyproject.toml` and `.claude-plugin/plugin.json`.
2. Run the checks in [CONTRIBUTING](../.github/CONTRIBUTING.md). CI also installs the built wheel and runs it outside the checkout.
3. Tag `vX.Y.Z` and publish a GitHub release.

## Refresh the bundled samples

```bash
curl -A "you@example.com" -o aapl.json https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json
python scripts/make_sample.py aapl.json AAPL src/atlas_pro/desk/samples/AAPL.json.gz
```

Then update the expected figures in `tests/test_desk_*.py` from the printed 10-K, not from the program's output.

## Demo site

Once: Settings, Pages, set the source to **GitHub Actions**. Then run the **Demo site** workflow by hand on `main`. It publishes only the static pages from `scripts/build_site.py`. After you have looked at the result, set it as the repository homepage and link it from the README.

## Repository settings

- Topics: `stock-analysis`, `investing`, `ai-agents`, `multi-agent`, `llm`, `sec-edgar`, `dcf`, `valuation`, `fact-checking`, `mcp-server`, `claude-code`, `ollama`, `fintech`, `python`.
- Social preview: `docs/assets/social-preview.png`.
- Turn on private vulnerability reporting, and Discussions when someone has time to answer.

## Announcing

Show what it does on a real company and let people try it in one command. Lead with the fact checker or the reverse DCF, not with the number of agents. Follow each community's self-promotion rules. No bought stars, no vote requests, no claims about returns.

Similar projects worth knowing, for comparison and credit: [TradingAgents](https://github.com/TauricResearch/TradingAgents), [AI Hedge Fund](https://github.com/virattt/ai-hedge-fund), [OpenBB](https://github.com/OpenBB-finance/OpenBB), [Ghostfolio](https://github.com/ghostfolio/ghostfolio). Atlas contains no code from them. Check licenses before borrowing any.
