"""Offline guided tour of Atlas: real engines, synthetic inputs, zero network calls.

Run ``atlas-demo`` (or ``python -m atlas_pro.showcase``) after installing the
package. Every number below is produced by the same functions the rest of the
system uses; only the inputs are fictional. No API key, broker, market data or
LLM provider is contacted. The "model" in the role memo step is a deterministic
mock that returns a fixed JSON memo, so you can see the governance checks that
wrap any real provider response.

Nothing here is investment advice, a price target or a performance claim.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .backtest import replay_periods
from .decision import decision_grid
from .performance import paired_performance
from .portfolio import portfolio_review
from .quant_validation import cscv_pbo, deflated_sharpe
from .research import scenario_grid
from .risk import ResearchRiskGate

AT = "2026-11-23T18:00:00Z"
SEED = 20261123
DISCLAIMER = (
    "Synthetic, fictional inputs. Research and education only; not financial, "
    "investment or tax advice. No orders are or can be placed."
)

# --------------------------------------------------------------------------
# Synthetic inputs (fictional company "ACME", fictional tickers)
# --------------------------------------------------------------------------


def _assumptions(growth, margin):
    return {
        "revenue": 1_000.0,  # USD millions, last fiscal year
        "growth": growth,
        "margin": margin,
        "tax": 0.21,
        "da_rate": [0.04] * 5,
        "capex_rate": [0.05] * 5,
        "nwc_rate": [0.10] * 5,
        "wacc": 0.09,
        "terminal_growth": 0.025,
        "net_debt": 200.0,
        "diluted_shares": 100.0,  # millions
    }


ASSUMPTIONS = {
    "bear": _assumptions([0.02, 0.02, 0.02, 0.02, 0.02], [0.14] * 5),
    "base": _assumptions([0.08, 0.07, 0.06, 0.05, 0.04], [0.18, 0.185, 0.19, 0.195, 0.20]),
    "bull": _assumptions([0.14, 0.12, 0.10, 0.08, 0.06], [0.20, 0.21, 0.22, 0.23, 0.24]),
}
TERMINAL_SCENARIOS = {
    "bear": {"probability": 0.25, "terminal_price": 18.0},
    "base": {"probability": 0.50, "terminal_price": 27.0},
    "bull": {"probability": 0.25, "terminal_price": 36.0},
}
QUOTE_PRICE = 22.0


def valuation_step():
    candidate = {
        "status": "CANDIDATE",
        "can_trade": False,
        "symbol": "FICTIONAL:ACME",
        "price": QUOTE_PRICE,
        "fundamental_evidence_ids": ["synthetic-10k-fy2025"],
        "market_evidence_ids": ["synthetic-quote-2026-11-23"],
        "available_at": "2026-11-22T12:00:00Z",
        "price_asof": AT,
    }
    grid = decision_grid(
        candidate=candidate,
        assumptions=ASSUMPTIONS,
        terminal_scenarios=TERMINAL_SCENARIOS,
        quote_price=QUOTE_PRICE,
        benchmark_return=0.07,
        at=AT,
        cost_fraction=0.001,
    )
    # Illustration only: what the Kelly maths would say IF the scenario
    # probabilities had been independently validated (they have not).
    kelly = scenario_grid(
        TERMINAL_SCENARIOS,
        price=QUOTE_PRICE,
        benchmark_return=0.07,
        cost_fraction=0.001,
        probabilities_validated=True,
    )
    return {"grid": grid, "illustrative_kelly": kelly}


def _iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


def risk_step(rng):
    now = datetime.fromisoformat(AT)
    names = {"FICT_A": "tech", "FICT_B": "tech", "FICT_C": "health", "FICT_D": "energy"}
    prices = {"FICT_A": 100.0, "FICT_B": 50.0, "FICT_C": 80.0, "FICT_D": 40.0}
    qty = {"FICT_A": 150, "FICT_B": 300, "FICT_C": 150, "FICT_D": 250}
    cash = 23_000.0
    nav = cash + sum(qty[s] * prices[s] for s in names)
    snapshot = {
        "as_of": _iso(now - timedelta(seconds=30)),
        "complete": True,
        "reconciled": True,
        "currency": "USD",
        "account_type": "cash",
        "evidence_ids": ["synthetic-account-snapshot"],
        "cash": cash,
        "nav": nav,
        "positions": [
            {
                "security_id": s,
                "quantity": qty[s],
                "price": prices[s],
                "asset_type": "common_equity",
                "unlevered": True,
                "price_asof": _iso(now - timedelta(seconds=20)),
                "evidence_ids": [f"synthetic-quote-{s}"],
            }
            for s in names
        ],
    }
    targets = {"FICT_A": 0.16, "FICT_B": 0.18, "FICT_C": 0.22, "FICT_D": 0.24, "CASH": 0.20}
    vols = {"FICT_A": 0.022, "FICT_B": 0.025, "FICT_C": 0.014, "FICT_D": 0.019, "CASH": 0.0}
    returns = []
    for i in range(250, 0, -1):
        day = now - timedelta(days=i)
        market = rng.gauss(0.0003, 0.009)
        row = {
            s: max(-0.95, market * (1.2 if names.get(s) == "tech" else 0.8) + rng.gauss(0, v))
            for s, v in vols.items()
            if s != "CASH"
        }
        row["CASH"] = 0.00015
        returns.append(
            {
                "at": _iso(day),
                "available_at": _iso(day + timedelta(hours=2)),
                "returns": row,
                "evidence_ids": [f"synthetic-bar-{i}"],
            }
        )
    stress = {
        "2008-style equity crash": {"FICT_A": -0.45, "FICT_B": -0.50, "FICT_C": -0.30, "FICT_D": -0.40, "CASH": 0.0},
        "rate shock": {"FICT_A": -0.20, "FICT_B": -0.25, "FICT_C": -0.08, "FICT_D": -0.05, "CASH": 0.0},
        "oil spike": {"FICT_A": -0.06, "FICT_B": -0.08, "FICT_C": -0.03, "FICT_D": 0.15, "CASH": 0.0},
    }
    limits = {
        "max_single_stock_weight": 0.20,
        "max_correlated_cluster_weight": 0.30,
        "max_gross_economic_leverage": 1.0,
        "max_turnover": 0.50,
        "max_cvar": 0.03,
        "max_stress_loss": 0.30,
        "min_cash_reserve_weight": 0.05,
        "max_economic_leverage": 1.0,
    }
    review = portfolio_review(snapshot, targets, returns, names, limits, at=AT, stress_scenarios=stress)
    gate = ResearchRiskGate().review({"status": "DRAFT_NOT_AUTHORIZED"}, {}, {"action": "BUY"}, at=AT)
    return {"review": review, "order_gate": gate, "targets": targets}


def backtest_step(rng):
    start = datetime(2025, 1, 2, 21, tzinfo=UTC)
    periods = []
    for m in range(12):
        s = start + timedelta(days=30 * m)
        e = s + timedelta(days=30)
        a, b = rng.gauss(0.009, 0.045), rng.gauss(0.006, 0.035)
        periods.append(
            {
                "signal_at": _iso(s - timedelta(hours=1)),
                "start_at": _iso(s),
                "end_at": _iso(e),
                "historical_universe_verified": True,
                "corporate_actions_verified": True,
                "universe_evidence_id": "synthetic-universe",
                "signal_evidence_available_at": [_iso(s - timedelta(days=1))],
                "weights": {"FICT_A": 0.5 if m % 2 == 0 else 0.3, "FICT_B": 0.3 if m % 2 == 0 else 0.5, "CASH": 0.2},
                "total_returns": {"FICT_A": a, "FICT_B": b, "CASH": 0.003},
                "benchmark_total_return": rng.gauss(0.007, 0.035),
            }
        )
    return replay_periods(periods, initial_nav=100_000.0, cost_bps=10.0)


def statistics_step(rng):
    n = 260
    sessions = [_iso(datetime(2025, 1, 2, 21, tzinfo=UTC) + timedelta(days=i)) for i in range(n)]
    rows = []
    for t in sessions:
        b = rng.gauss(0.0003, 0.010)
        rows.append(
            {
                "at": t,
                "net_return": 0.0002 + 0.9 * b + rng.gauss(0, 0.004),
                "benchmark_total_return": b,
                "evidence_ids": ["synthetic"],
                "cash_flow_adjusted": True,
                "net_of_costs": True,
            }
        )
    perf = paired_performance(rows, expected_sessions=sessions, risk_free_annual=0.04)
    # Overfitting audit: 20 registered strategy variants over ~4 years of days.
    # Case A is pure noise; in case B variant 0 has a genuine positive edge.
    k, days = 20, 1040
    noise = [[rng.gauss(0.0, 0.01) for _ in range(k)] for _ in range(days)]
    edge = [[rng.gauss((0.002 if j == 0 else 0.0), 0.01) for j in range(k)] for _ in range(days)]
    return {"performance": perf, "noise_only": _overfit_audit(noise), "one_real_edge": _overfit_audit(edge)}


def _overfit_audit(matrix):
    k = len(matrix[0])
    trial_sharpes = []
    for j in range(k):
        col = [r[j] for r in matrix]
        mu = sum(col) / len(col)
        sd = math.sqrt(sum((x - mu) ** 2 for x in col) / (len(col) - 1))
        trial_sharpes.append(mu / sd)
    best = max(range(k), key=lambda j: trial_sharpes[j])
    dsr = deflated_sharpe(
        [r[best] for r in matrix], trial_sharpes=trial_sharpes, effective_trials=k, independent_observations=len(matrix)
    )
    return {"best_trial": best, "deflated_sharpe": dsr, "pbo": cscv_pbo(matrix, blocks=8)}


def role_memo_step():
    """Run one real role prompt through the research runtime with a mock model."""
    from .runtime import ResearchModelRunner
    from .skill_contracts import contract, task_id

    role_id = "A011"
    role = {"agent_id": role_id, "role": "CIO Orchestrator", "data_scope": "public_only", "minimum_effort": "medium"}
    docs = [
        {"doc_id": "doc-10k-revenue", "text": "Synthetic 10-K: FY2025 revenue USD 1.0bn, up 8% year over year."},
        {
            "doc_id": "doc-10k-risk",
            "text": "Synthetic 10-K risk factor: customer concentration; top client 22% of revenue.",
        },
    ]

    class Gateway:
        def __init__(self):
            self.roles = {role_id: role}
            self.registry = {"mock": {"provider": "anthropic", "model_id": "mock-model"}}

        def select_and_reserve(self, **_):
            return {"status": "RESERVED", "model": "mock", "mock": True}

    class Index:
        def search(self, *_, **__):
            return docs

    def make_transport(cited):
        def transport(provider, body):
            memo = {
                "claims": [{"claim": "Revenue grew 8% in FY2025.", "evidence_ids": [cited]}],
                "uncertainties": ["Customer concentration could compress margins."],
                "countercase": "Growth may be cyclical; one client is 22% of revenue.",
            }
            return {
                "model": "mock-model",
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": json.dumps(memo)}],
                "usage": {"input_tokens": 100, "output_tokens": 60},
            }

        return transport

    kwargs = {
        "role_id": role_id,
        "task_set": task_id(role_id),
        "request_id": "demo",
        "security_id": "FICTIONAL:ACME",
        "query": contract(role_id)["research_query"],
        "at": AT,
    }
    accepted = ResearchModelRunner(Gateway(), Index(), make_transport("doc-10k-revenue")).run(**kwargs)
    rejected = ResearchModelRunner(Gateway(), Index(), make_transport("made-up-source")).run(**kwargs)
    return {"accepted": accepted, "hallucinated_citation": rejected}


def run(seed=SEED):
    rng = random.Random(seed)
    return {
        "disclaimer": DISCLAIMER,
        "network_calls": 0,
        "llm_calls": 0,
        "broker_calls": 0,
        "valuation": valuation_step(),
        "risk": risk_step(rng),
        "backtest": backtest_step(rng),
        "statistics": statistics_step(rng),
        "role_memo": role_memo_step(),
    }


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------


def _pct(x, d=1):
    return "n/a" if x is None else f"{x * 100:.{d}f}%"


def _money(x):
    return f"${x:,.2f}"


def _first(items, n=3):
    items = list(items)
    if not items:
        return "research only"
    more = f" and {len(items) - n} more" if len(items) > n else ""
    return ", ".join(items[:n]) + more


def render_text(r):
    g = r["valuation"]["grid"]
    k = r["valuation"]["illustrative_kelly"]
    risk, rv = r["risk"], r["risk"]["review"]
    bt, st = r["backtest"], r["statistics"]
    perf, noise, edge = st["performance"], st["noise_only"], st["one_real_edge"]
    memo_ok, memo_bad = r["role_memo"]["accepted"], r["role_memo"]["hallucinated_citation"]
    fv = g["fair_values_today"]
    sens = g["sensitivity"]
    lines = [
        "ATLAS INVESTMENT OS: OFFLINE GUIDED TOUR",
        "=" * 60,
        r["disclaimer"],
        f"Network calls: {r['network_calls']} | LLM calls: {r['llm_calls']} | Broker calls: {r['broker_calls']}",
        "",
        "1) Valuation desk: FCFF DCF on fictional ACME (quote $22.00)",
        f"   Fair value today   bear {_money(fv['bear'])} | base {_money(fv['base'])} | bull {_money(fv['bull'])}",
        f"   Base margin of safety {_pct(g['base_margin_of_safety'])}, terminal value share {_pct(g['valuation_schedules']['base']['terminal_value_share'])}",
        f"   Reverse DCF: the $22 price implies {_pct(g['reverse_dcf']['implied_growth'], 2)} constant revenue growth",
        "   Sensitivity (value/share; rows WACC -1/0/+1pt, cols terminal g -0.5/0/+0.5pt):",
    ]
    for off, row in zip(sens["wacc_offsets"], sens["values"]):
        lines.append(
            f"     WACC {9 + off * 100:4.1f}%  " + "  ".join("   n/a" if x is None else f"{x:6.2f}" for x in row)
        )
    lines += [
        f"   12-month scenarios: expected return {_pct(g['future_scenarios']['expected_return'])}, worst {_pct(g['future_scenarios']['worst_scenario_return'])}",
        f"   Decision: {g['decision']} ({g['reason']})",
        f"   Illustrative Kelly IF probabilities were validated (capped at 15%): {_pct(k['kelly_capped_single_asset'])} (quarter-Kelly {_pct(k['quarter_kelly_before_portfolio_constraints'])})",
        "",
        "2) Portfolio and risk desk: shadow review of a fictional cash account",
        f"   Target weights {', '.join(f'{s} {w:.0%}' for s, w in risk['targets'].items())}",
        f"   95% CVaR (daily) {_pct(rv['metrics']['cvar'], 2)} | worst stress loss {_pct(rv['metrics']['worst_stress_loss'])} | turnover {_pct(rv['metrics']['turnover'])}",
        f"   Largest single name {_pct(rv['metrics']['single'])} | largest cluster {_pct(rv['metrics']['cluster'])}",
        f"   Result: {rv['status']}"
        + (f" -> limits breached: {', '.join(rv['reasons'])}" if rv["reasons"] else " (all limits pass)"),
        f"   Order gate on a BUY request: {risk['order_gate']['status']} ({_first(risk['order_gate'].get('reasons', []))})",
        "",
        "3) Quant desk: 12-period self-financing replay with 10 bp costs",
        f"   Total return {_pct(bt['total_return'])} vs benchmark {_pct(bt['benchmark_return'])}, costs {_money(bt['total_cost'])}, max drawdown {_pct(abs(bt['max_drawdown_at_period_boundaries']))}",
        "",
        "4) Audit desk: is the edge real or luck?",
        f"   Sharpe {perf['annualized_sharpe']:.2f}, information ratio {perf['information_ratio']:.2f}, max drawdown {_pct(perf['max_drawdown'])}",
        "   Pick the best of 20 backtested variants. Does it survive multiple-testing checks?",
        f"   All noise:      deflated Sharpe prob {noise['deflated_sharpe']['deflated_sharpe_probability']:.2f}, overfitting prob (CSCV) {noise['pbo']['pbo']:.2f}",
        f"   One real edge:  deflated Sharpe prob {edge['deflated_sharpe']['deflated_sharpe_probability']:.2f}, overfitting prob (CSCV) {edge['pbo']['pbo']:.2f}",
        "   (Trust a winner only when the first number is near 1 and the second near 0.)",
        "",
        "5) CIO desk: role-scoped LLM memo with a mock model",
        f"   Cited a retrieved document   -> {memo_ok['status']}, can_trade={memo_ok['can_trade']}",
        f"   Cited a made-up source       -> {memo_bad['status']} (hallucinated citations are rejected)",
        "",
        'Next: atlas-core catalog --roles "config/50 agent manifest.json" | atlas-quant --demo | atlas-employee A011',
    ]
    return "\n".join(lines)


def render_html(r):
    text = render_text(r)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        "<title>Atlas offline guided tour</title><style>body{background:#0f1726;color:#e6edf7;"
        "font:15px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;margin:0}main{max-width:1000px;margin:auto;padding:32px 20px}"
        "pre{white-space:pre-wrap;background:#172235;border:1px solid #2b3a55;border-radius:10px;padding:20px}"
        "p{color:#aebcd0}</style></head><body><main><p>SYNTHETIC RESEARCH DEMO</p><pre>"
        + html.escape(text)
        + "</pre></main></body></html>"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print the full machine-readable result")
    parser.add_argument("--html", type=Path, help="also write a self-contained HTML report to this path")
    parser.add_argument("--seed", type=int, default=SEED, help="random seed for the synthetic inputs")
    args = parser.parse_args(argv)
    result = run(args.seed)
    if args.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        print(render_text(result))
    if args.html:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(render_html(result), encoding="utf-8")
        print(f"\nHTML report: {args.html.resolve()}", file=sys.stderr)
    ok = (
        result["role_memo"]["accepted"]["status"] == "UNVERIFIED_RESEARCH_MEMO"
        and result["role_memo"]["hallucinated_citation"]["status"] == "MODEL_OUTPUT_REJECTED"
        and result["risk"]["order_gate"]["status"] == "BLOCK"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
