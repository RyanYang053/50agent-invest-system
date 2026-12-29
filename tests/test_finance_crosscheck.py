"""Independent cross-checks of the core finance maths against closed forms.

Each test recomputes a number from first principles (not by calling the code
under test twice), so a silent formula regression fails loudly.
"""

import math
import random
from datetime import UTC, datetime, timedelta
from statistics import NormalDist

import pytest

from atlas_pro.backtest import replay_periods, self_financing_rebalance
from atlas_pro.performance import paired_performance
from atlas_pro.portfolio import tail_loss
from atlas_pro.quant_validation import cscv_pbo, deflated_sharpe
from atlas_pro.research import dcf, reverse_dcf, scenario_grid


def _flat(g, n=5, **over):
    base = {
        "revenue": 100.0,
        "growth": [g] * n,
        "margin": [0.2] * n,
        "tax": 0.25,
        "da_rate": [0.05] * n,
        "capex_rate": [0.06] * n,
        "nwc_rate": [0.1] * n,
        "wacc": 0.1,
        "terminal_growth": g,
        "net_debt": 50.0,
        "diluted_shares": 10.0,
    }
    return base | over


@pytest.mark.parametrize("g", [0.0, 0.02, 0.04])
def test_dcf_equals_gordon_growth_when_growth_is_constant(g):
    # If every year grows at the terminal rate, FCFF grows at g forever and the
    # explicit + terminal DCF must collapse to FCFF_1 / (WACC - g).
    a = _flat(g)
    r1 = 100.0 * (1 + g)
    fcff1 = r1 * 0.2 * (1 - 0.25) + r1 * 0.05 - r1 * 0.06 - (r1 - 100.0) * 0.1
    ev = fcff1 / (0.1 - g)
    out = dcf(**a)
    assert out["enterprise_value"] == pytest.approx(ev, rel=1e-12)
    assert out["value_per_share"] == pytest.approx((ev - 50.0) / 10.0, rel=1e-12)


def test_dcf_hand_computed_schedule():
    a = {
        "revenue": 1000.0,
        "growth": [0.10, 0.08, 0.06],
        "margin": [0.15, 0.16, 0.17],
        "tax": 0.2,
        "da_rate": [0.03] * 3,
        "capex_rate": [0.04] * 3,
        "nwc_rate": [0.05] * 3,
        "wacc": 0.09,
        "terminal_growth": 0.03,
        "net_debt": 100.0,
        "diluted_shares": 20.0,
    }
    rev, pv, fcffs = 1000.0, 0.0, []
    for t, (g, m) in enumerate(zip(a["growth"], a["margin"]), start=1):
        new = rev * (1 + g)
        f = new * m * 0.8 + new * 0.03 - new * 0.04 - (new - rev) * 0.05
        pv += f / 1.09**t
        fcffs.append(f)
        rev = new
    term_rev = rev * 1.03
    term = term_rev * 0.17 * 0.8 + term_rev * 0.03 - term_rev * 0.04 - (term_rev - rev) * 0.05
    ev = pv + term / (0.09 - 0.03) / 1.09**3
    out = dcf(**a)
    assert [r["fcff"] for r in out["schedule"]] == pytest.approx(fcffs, rel=1e-12)
    assert out["enterprise_value"] == pytest.approx(ev, rel=1e-12)
    assert out["value_per_share"] == pytest.approx((ev - 100.0) / 20.0, rel=1e-12)


def test_dcf_negative_ebit_pays_no_tax():
    a = _flat(0.02, margin=[-0.05] * 4 + [0.25])
    out = dcf(**a)
    first = out["schedule"][0]
    r1 = 102.0
    assert first["fcff"] == pytest.approx(r1 * -0.05 + r1 * 0.05 - r1 * 0.06 - 2.0 * 0.1)


def test_reverse_dcf_recovers_the_growth_that_produced_the_price():
    a = _flat(0.02) | {"growth": [0.07] * 5}
    price = dcf(**a)["value_per_share"]
    out = reverse_dcf(price, a)
    assert out["status"] == "SOLVED"
    assert out["implied_growth"] == pytest.approx(0.07, abs=1e-9)


def test_kelly_matches_binary_closed_form():
    # Win +100% with p=0.6, lose -50% with q=0.4 -> f* = p/a - q/b = 0.6/0.5 - 0.4/1.0 = 0.8
    scenarios = {
        "bear": {"probability": 0.4, "terminal_price": 50.0},
        "base": {"probability": 0.0, "terminal_price": 100.0},
        "bull": {"probability": 0.6, "terminal_price": 200.0},
    }
    out = scenario_grid(scenarios, price=100.0, benchmark_return=0.0, probabilities_validated=True, max_fraction=0.95)
    assert out["kelly_capped_single_asset"] == pytest.approx(0.8, abs=1e-9)
    assert out["expected_return"] == pytest.approx(0.4, abs=1e-12)
    capped = scenario_grid(
        scenarios, price=100.0, benchmark_return=0.0, probabilities_validated=True, max_fraction=0.15
    )
    assert capped["kelly_capped_single_asset"] == pytest.approx(0.15)
    unvalidated = scenario_grid(scenarios, price=100.0, benchmark_return=0.0)
    assert unvalidated["kelly_capped_single_asset"] is None and unvalidated["decision"] == "WAIT"


def test_expected_shortfall_matches_definition():
    rets = [-i / 100 for i in range(1, 101)]
    assert tail_loss(rets, 0.95) == pytest.approx((1.00 + 0.99 + 0.98 + 0.97 + 0.96) / 5)
    # Fractional tail mass: 30 observations at 95% -> 1.5 observations in the tail.
    rets = [-i / 100 for i in range(1, 31)]
    assert tail_loss(rets, 0.95) == pytest.approx((0.30 + 0.5 * 0.29) / 1.5)


def test_self_financing_rebalance_from_cash():
    # All cash -> 100% one stock with cost c: invest s with s + c*s = 1.
    c = 0.002
    turnover, fee = self_financing_rebalance({"A": 1.0}, {"CASH": 1.0}, c)
    assert turnover == pytest.approx(1 / (1 + c), rel=1e-12)
    assert fee == pytest.approx(c / (1 + c), rel=1e-12)


def _periods(n, ret_a, bench):
    out = []
    for i in range(n):
        s = f"2025-{i + 1:02d}-02T21:00:00Z"
        e = f"2025-{i + 2:02d}-02T21:00:00Z"
        out.append(
            {
                "signal_at": f"2025-{i + 1:02d}-02T20:00:00Z",
                "start_at": s,
                "end_at": e,
                "historical_universe_verified": True,
                "corporate_actions_verified": True,
                "universe_evidence_id": "u",
                "signal_evidence_available_at": [f"2025-{i + 1:02d}-01T00:00:00Z"],
                "weights": {"A": 1.0},
                "total_returns": {"A": ret_a[i]},
                "benchmark_total_return": bench[i],
            }
        )
    return out


def test_replay_compounds_and_charges_only_initial_buy():
    rets = [0.05, -0.10, 0.02]
    out = replay_periods(_periods(3, rets, [0.0] * 3), initial_nav=100.0, cost_bps=10.0)
    expected = 100.0 / (1 + 0.001)
    for r in rets:
        expected *= 1 + r
    assert out["rows"][-1]["nav"] == pytest.approx(expected, rel=1e-12)
    # Holding 100% A, drift keeps the weight at 100%, so later periods trade nothing.
    assert [r["fee"] for r in out["rows"][1:]] == pytest.approx([0.0, 0.0], abs=1e-12)
    # Peak is reached after the +5% period, so the worst period-end drawdown is the -10% month.
    assert out["max_drawdown_at_period_boundaries"] == pytest.approx(-0.10, rel=1e-9)
    assert out["total_return"] == pytest.approx(expected / 100.0 - 1, rel=1e-12)
    assert out["can_trade"] is False


def test_sharpe_drawdown_and_information_ratio_match_hand_calculation():
    rng = random.Random(7)
    n = 300
    t0 = datetime(2025, 1, 1, 21, tzinfo=UTC)
    sessions = [(t0 + timedelta(days=i)).isoformat() for i in range(n)]
    p = [rng.gauss(0.0005, 0.01) for _ in range(n)]
    b = [rng.gauss(0.0003, 0.009) for _ in range(n)]
    rows = [
        {
            "at": s,
            "net_return": x,
            "benchmark_total_return": y,
            "evidence_ids": ["x"],
            "cash_flow_adjusted": True,
            "net_of_costs": True,
        }
        for s, x, y in zip(sessions, p, b)
    ]
    out = paired_performance(rows, expected_sessions=sessions, risk_free_annual=0.03)

    def mean(v):
        return sum(v) / len(v)

    def sd(v):
        m = mean(v)
        return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))

    rf = 1.03 ** (1 / 252) - 1
    assert out["annualized_sharpe"] == pytest.approx((mean(p) - rf) / sd(p) * math.sqrt(252), rel=1e-10)
    ex = [x - y for x, y in zip(p, b)]
    assert out["information_ratio"] == pytest.approx(mean(ex) / sd(ex) * math.sqrt(252), rel=1e-10)
    w, peak, mdd = 1.0, 1.0, 0.0
    for x in p:
        w *= 1 + x
        peak = max(peak, w)
        mdd = max(mdd, 1 - w / peak)
    assert out["max_drawdown"] == pytest.approx(mdd, rel=1e-12)
    assert out["annualized_return"] == pytest.approx(w ** (252 / n) - 1, rel=1e-12)


def _exact_expected_max_normal(n, lo=-10.0, hi=10.0, steps=40000):
    nd = NormalDist()
    h = (hi - lo) / steps
    total = 0.0
    for i in range(steps + 1):
        x = lo + i * h
        w = 0.5 if i in (0, steps) else 1.0
        total += w * x * n * nd.pdf(x) * nd.cdf(x) ** (n - 1)
    return total * h


@pytest.mark.parametrize("n_trials", [10, 50, 200])
def test_deflated_sharpe_expected_max_is_close_to_exact_order_statistic(n_trials):
    rng = random.Random(n_trials)
    xs = [rng.gauss(0.001, 0.01) for _ in range(300)]
    trials = [rng.gauss(0, 1) for _ in range(n_trials)]
    out = deflated_sharpe(xs, trial_sharpes=trials, effective_trials=n_trials, independent_observations=300)
    sd = math.sqrt(sum((t - sum(trials) / len(trials)) ** 2 for t in trials) / (len(trials) - 1))
    exact = sd * _exact_expected_max_normal(n_trials)
    # Bailey & Lopez de Prado's Gumbel approximation is accurate to a few percent.
    assert out["expected_null_max_sharpe"] == pytest.approx(exact, rel=0.03)


def test_deflated_sharpe_matches_published_formula():
    rng = random.Random(3)
    xs = [rng.gauss(0.0008, 0.01) for _ in range(500)]
    trials = [rng.gauss(0, 0.03) for _ in range(30)]
    out = deflated_sharpe(xs, trial_sharpes=trials, effective_trials=30, independent_observations=500)
    n = len(xs)
    m = sum(xs) / n
    m2 = sum((x - m) ** 2 for x in xs) / n
    sr = m / math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    g3 = sum((x - m) ** 3 for x in xs) / n / m2**1.5
    g4 = sum((x - m) ** 4 for x in xs) / n / m2**2
    nd = NormalDist()
    tm = sum(trials) / len(trials)
    v = math.sqrt(sum((t - tm) ** 2 for t in trials) / (len(trials) - 1))
    gamma = 0.5772156649015329
    sr0 = v * ((1 - gamma) * nd.inv_cdf(1 - 1 / 30) + gamma * nd.inv_cdf(1 - 1 / (30 * math.e)))
    psr = nd.cdf((sr - sr0) * math.sqrt(n - 1) / math.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr**2))
    assert out["deflated_sharpe_probability"] == pytest.approx(psr, rel=1e-12)


def test_pbo_separates_noise_from_a_real_edge():
    rng = random.Random(11)
    k, n = 12, 960
    noise = [[rng.gauss(0, 0.01) for _ in range(k)] for _ in range(n)]
    edge = [[rng.gauss(0.002 if j == 0 else 0.0, 0.01) for j in range(k)] for _ in range(n)]
    assert 0.2 < cscv_pbo(noise, blocks=8)["pbo"] < 0.9
    assert cscv_pbo(edge, blocks=8)["pbo"] < 0.05
