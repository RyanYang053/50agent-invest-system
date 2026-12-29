"""The offline guided tour (`atlas-demo`) is the first thing a new user runs."""

import json
import socket

import pytest

from atlas_pro import showcase


@pytest.fixture(scope="module")
def tour():
    return showcase.run()


def test_tour_is_offline_and_deterministic(tour, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("the offline tour must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    again = showcase.run()
    assert again["network_calls"] == again["llm_calls"] == again["broker_calls"] == 0
    assert json.dumps(again, sort_keys=True, default=str) == json.dumps(tour, sort_keys=True, default=str)


def test_valuation_is_ordered_and_research_only(tour):
    grid = tour["valuation"]["grid"]
    assert '"can_trade": true' not in json.dumps(grid, default=str)
    kelly = tour["valuation"]["illustrative_kelly"]
    assert 0 <= kelly["kelly_capped_single_asset"] <= 0.15


def test_risk_gate_blocks_orders(tour):
    assert tour["risk"]["order_gate"]["status"] == "BLOCK"


def test_overfitting_audit_tells_noise_from_edge(tour):
    stats = tour["statistics"]
    assert stats["one_real_edge"]["pbo"]["pbo"] < stats["noise_only"]["pbo"]["pbo"]
    assert (
        stats["one_real_edge"]["deflated_sharpe"]["deflated_sharpe_probability"]
        > stats["noise_only"]["deflated_sharpe"]["deflated_sharpe_probability"]
    )


def test_model_memo_with_unknown_citation_is_rejected(tour):
    memo = tour["role_memo"]
    assert memo["accepted"]["status"] == "UNVERIFIED_RESEARCH_MEMO"
    assert memo["hallucinated_citation"]["status"] == "MODEL_OUTPUT_REJECTED"


def test_cli_text_json_and_html(tour, tmp_path, capsys, monkeypatch):
    # The engines already ran in the fixture; reuse that result to keep the suite fast.
    monkeypatch.setattr(showcase, "run", lambda seed=showcase.SEED: tour)
    assert showcase.main([]) == 0
    out = capsys.readouterr().out
    assert "SYNTHETIC" in out.upper() and "not financial" in out.lower()

    assert showcase.main(["--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["risk"]["order_gate"]["status"] == "BLOCK"

    html = tmp_path / "nested" / "tour.html"
    assert showcase.main(["--html", str(html)]) == 0
    page = html.read_text(encoding="utf-8")
    assert "Content-Security-Policy" in page and "SYNTHETIC RESEARCH DEMO" in page
    # Re-running overwrites instead of failing.
    assert showcase.main(["--html", str(html)]) == 0
