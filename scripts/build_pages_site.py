"""Build the static demo site published to GitHub Pages.

Every figure comes from running this checkout's real engines through the
offline guided tour (`atlas-demo`) on fictional inputs. No API key, model,
broker or network request is used, and the output contains no JavaScript and
no external resources.

    python scripts/build_pages_site.py --output _site
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))
from pages_kit import (  # noqa: E402
    bar, build_info, cards, esc, line_chart, money, num, page, pct, pill, table, write,
)

REPO = "https://github.com/RyanYang053/50agent-invest-system"


def status_pill(status: str) -> tuple:
    tone = "bad" if status in {"BLOCK", "MODEL_OUTPUT_REJECTED"} else "warn" if status in {"WAIT"} else "good"
    return ("html", pill(status.replace("_", " "), tone))


def build(out: Path) -> None:
    from atlas_pro.showcase import run as run_tour

    sha, when = build_info(ROOT)
    tour = run_tour()
    roles = json.loads((ROOT / "config" / "50 agent manifest.json").read_text(encoding="utf-8"))
    teams = sorted({r["team"] for r in roles})
    if tour["network_calls"] or tour["llm_calls"] or tour["broker_calls"]:
        raise SystemExit("The guided tour must stay offline")
    body = ""

    body += '<h2 id="overview">One research desk, fully offline</h2>'
    body += ('<p>The cards below come from <code>atlas-demo</code>, which runs the real valuation, risk, backtest, '
             'overfitting-audit and memo engines on fictional inputs.</p>')
    body += cards([
        ("Specialist roles", str(len(roles)), f"in {len(teams)} teams"),
        ("Network calls", str(tour["network_calls"]), "during this tour"),
        ("LLM calls", str(tour["llm_calls"]), "mock model only"),
        ("Broker calls", str(tour["broker_calls"]), "order gateway disabled"),
        ("Roles that can trade", str(sum(bool(r.get("can_place_live_orders")) for r in roles)), "by design"),
    ])

    grid = tour["valuation"]["grid"]
    fv = grid["fair_values_today"]
    body += '<h2 id="valuation">1. Valuation desk</h2>'
    body += f'<p>FCFF discounted cash flow on the fictional {esc(grid["symbol"].split(":")[-1])}, quoted at ${esc(num(grid["price"]))}.</p>'
    body += cards([
        ("Bear value", f'${num(fv["bear"])}', "per share"),
        ("Base value", f'${num(fv["base"])}', "per share"),
        ("Bull value", f'${num(fv["bull"])}', "per share"),
        ("Margin of safety", pct(grid["base_margin_of_safety"]), "base case"),
        ("Price implies", pct(grid["reverse_dcf"]["implied_growth"], 2), "revenue growth (reverse DCF)"),
    ])
    sens = grid["sensitivity"]
    body += "<h3>Sensitivity: value per share</h3>"
    body += table(
        ["WACC change"] + [f"Terminal g {o * 100:+.1f}pt" for o in sens["terminal_growth_offsets"]],
        [[f"{w * 100:+.0f}pt"] + [f"${v:,.2f}" for v in row] for w, row in zip(sens["wacc_offsets"], sens["values"])],
        numeric=(1, 2, 3),
    )
    fs = grid["future_scenarios"]
    body += "<h3>12-month scenarios</h3>"
    body += table(["Scenario", "Probability", "Price", "Return"],
                  [(s["name"], pct(s["probability"], 0), f'${num(s["terminal_price"])}', pct(s["return"], 1, True)) for s in fs["scenarios"]],
                  numeric=(1, 2, 3))
    body += table(["Decision", "Why"], [(status_pill(grid["decision"]), grid["reason"])])

    review, gate = tour["risk"]["review"], tour["risk"]["order_gate"]
    m = review["metrics"]
    body += '<h2 id="risk">2. Portfolio and risk desk</h2><p>A shadow review of a fictional target portfolio against hard limits.</p>'
    body += cards([
        ("Largest position", pct(m["single"]), ""),
        ("Largest cluster", pct(m["cluster"]), "correlated names"),
        ("Cash", pct(m["cash"]), ""),
        ("Daily CVaR 95%", pct(m["cvar"], 2), f'{review["observations"]} observations'),
        ("Worst stress loss", pct(m["worst_stress_loss"]), ""),
        ("Turnover", pct(m["turnover"]), ""),
    ])
    body += table(["Target", "Weight", ""], [(k, pct(v, 0), bar(v / 0.3)) for k, v in tour["risk"]["targets"].items()], numeric=(1,))
    body += table(["Stress scenario", "Portfolio impact"], [(k, pct(v, 1, True)) for k, v in review["stress"].items()], numeric=(1,))
    body += table(["Check", "Result", "Reasons"], [
        ("Risk review", status_pill(review["status"]), ", ".join(r.replace("_", " ") for r in review["reasons"])),
        ("Order gate on a BUY request", status_pill(gate["status"]), f'{len(gate["reasons"])} reasons, for example ' + ", ".join(r.replace("_", " ").lower() for r in gate["reasons"][:3])),
    ])

    bt = tour["backtest"]
    body += '<h2 id="quant">3. Quant desk</h2>'
    body += f'<p>A 12-period self-financing replay with transaction costs. Total return {esc(pct(bt["total_return"]))} vs benchmark {esc(pct(bt["benchmark_return"]))}, costs {esc(money(bt["total_cost"]))}.</p>'
    start = 100_000.0
    port = [("start", start)] + [(r["end_at"][:10], r["nav"]) for r in bt["rows"]]
    bench = [("start", start)] + [(r["end_at"][:10], r["benchmark_nav"]) for r in bt["rows"]]
    body += line_chart(port, compare=bench, names=("Strategy NAV", "Benchmark"), label="Replay NAV vs benchmark")

    stats = tour["statistics"]
    perf = stats["performance"]
    body += '<h2 id="audit">4. Audit desk: real edge or luck?</h2>'
    body += cards([
        ("Sharpe", num(perf["annualized_sharpe"]), "annualized"),
        ("Information ratio", num(perf["information_ratio"]), ""),
        ("Max drawdown", pct(perf["max_drawdown"]), ""),
        ("Volatility", pct(perf["annualized_volatility"]), "annualized"),
    ])
    body += '<p>Pick the best of 20 backtested variants, then ask whether it survives multiple-testing checks. Trust a winner only when the deflated Sharpe probability is near 1 and the probability of overfitting is near 0.</p>'
    body += table(
        ["Case", "Deflated Sharpe probability", "Probability of overfitting (CSCV)", "Verdict"],
        [
            ("All 20 variants are noise", num(stats["noise_only"]["deflated_sharpe"]["deflated_sharpe_probability"]), num(stats["noise_only"]["pbo"]["pbo"]), ("html", pill("luck", "bad"))),
            ("One variant has a real edge", num(stats["one_real_edge"]["deflated_sharpe"]["deflated_sharpe_probability"]), num(stats["one_real_edge"]["pbo"]["pbo"]), ("html", pill("survives"))),
        ],
        numeric=(1, 2),
    )

    memo = tour["role_memo"]
    accepted = memo["accepted"]
    body += '<h2 id="memo">5. CIO desk: memos must cite evidence</h2>'
    body += '<p>A role-scoped memo from a mock model. Citations are checked against the documents that were actually retrieved.</p>'
    body += table(["Model reply", "Outcome", "Can trade?"], [
        ("Cites a retrieved 10-K excerpt", status_pill(accepted["status"]), "No"),
        ("Cites a made-up source", status_pill(memo["hallucinated_citation"]["status"]), "No"),
    ])
    claim = accepted["memo"]["claims"][0]
    body += table(["Accepted memo", ""], [
        ("Claim", f'{claim["claim"]} (evidence: {", ".join(claim["evidence_ids"])})'),
        ("Uncertainty", "; ".join(accepted["memo"]["uncertainties"])),
        ("Countercase", accepted["memo"]["countercase"]),
    ])

    if any(r.get("can_change_investment_policy") or r.get("can_place_live_orders") for r in roles):
        raise SystemExit("Role catalog changed: update the sentence about policy and order permissions")
    body += f'<h2 id="roles">The {len(roles)} roles</h2><p>The configured catalog. Every role is scoped to its data and tools, and none can change policy or place an order.</p>'
    rows = [(r["agent_id"], r["team"], r["role"], r["data_scope"].replace("_", " "), r["decision_impact"]) for r in roles]
    body += table(["ID", "Team", "Role", "Data scope", "Decision impact"], rows)

    body += '<h2 id="try">Run it yourself</h2><p>The same tour on your machine. No API keys, broker account or network needed.</p>'
    body += "<pre><code>" + esc(
        f"git clone {REPO}.git\ncd 50agent-invest-system\npython -m venv .venv && source .venv/bin/activate\n"
        "pip install -e .\natlas-demo            # add --html tour.html for a report"
    ) + "</code></pre>"

    with tempfile.TemporaryDirectory(prefix="atlas-pages-") as tmp:
        report = Path(tmp) / "report.html"
        done = subprocess.run([sys.executable, str(ROOT / "scripts" / "demo.py"), "--output", str(report)],
                              cwd=ROOT, capture_output=True, text=True, timeout=300)
        if done.returncode != 0:
            raise SystemExit("scripts/demo.py failed:\n" + done.stdout + done.stderr)
        report_html = report.read_text(encoding="utf-8")

    hero = (
        "<h1>Atlas Investment OS</h1>"
        '<p class="lead">An open-source investment research desk with 50 specialist AI roles, where every number is reproducible, '
        "every claim cites its source, and nothing can place a trade.</p>"
        '<div class="actions">'
        f'<a class="btn primary" href="{REPO}">View on GitHub</a>'
        f'<a class="btn" href="{REPO}/releases/latest">Latest release</a>'
        '<a class="btn" href="#try">Run it yourself</a>'
        '<a class="btn" href="report.html">Integration report</a></div>'
        '<div class="chips"><span class="chip">Fictional inputs</span><span class="chip">0 network, LLM or broker calls</span>'
        f'<span class="chip">Built from commit {esc(sha)} on {esc(when)}</span></div>'
    )
    toc = [("overview", "Overview"), ("valuation", "Valuation"), ("risk", "Risk"), ("quant", "Quant"), ("audit", "Audit"),
           ("memo", "Memos"), ("roles", "50 roles"), ("try", "Run it")]
    footer = (
        f'<p>Every figure on this page was computed during the build by <a href="{REPO}">this repository</a>\'s engines on fictional inputs. '
        "Research and education only; nothing here is financial, investment or tax advice.</p>"
        f'<p>MIT License · <a href="{REPO}/issues">Report an issue</a></p>'
    )
    out.mkdir(parents=True, exist_ok=True)
    write(out / "index.html", page(
        title="Atlas Investment OS: live demo", description="Open-source research desk with 50 AI roles. Offline demo on fictional inputs.",
        kicker="LIVE DEMO · FICTIONAL INPUTS", hero=hero, toc=toc, body=body, footer=footer,
    ))
    write(out / "report.html", report_html)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Site: {(out / 'index.html').resolve()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=Path("_site"), help="directory to write (default: _site)")
    build(parser.parse_args().output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
