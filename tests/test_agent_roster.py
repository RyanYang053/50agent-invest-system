"""Safety properties of the 50-agent roster. These must hold for every change."""

import json
from importlib.resources import files

CONFIG = files("atlas_pro").joinpath("config")
AGENTS = json.loads(CONFIG.joinpath("agents.json").read_text(encoding="utf-8"))
MODELS = json.loads(CONFIG.joinpath("model_registry.json").read_text(encoding="utf-8"))
RULES = json.loads(CONFIG.joinpath("event_rules.json").read_text(encoding="utf-8"))
LOCAL = {"private_only", "local_only"}


def test_fifty_unique_agents_in_ten_teams_of_five():
    assert len(AGENTS) == len({a["agent_id"] for a in AGENTS}) == 50
    teams = [a["team"] for a in AGENTS]
    assert len(set(teams)) == 10 and all(teams.count(t) == 5 for t in teams)


def test_no_agent_can_trade_change_policy_or_promote_a_strategy():
    for agent in AGENTS:
        assert agent["can_place_live_orders"] is False
        assert agent["can_change_investment_policy"] is False
        assert agent["can_promote_strategy"] is False


def test_private_data_never_routes_to_a_public_model():
    for agent in AGENTS:
        for model in filter(None, (agent["primary_model"], agent["fallback_model"])):
            assert model in MODELS
            if agent["data_scope"] == "private_only":
                assert MODELS[model]["data_scope"] in LOCAL
        if agent["data_scope"] == "local_only":
            assert agent["primary_model"] == "deterministic"


def test_event_rules_only_name_known_agents_and_never_trade():
    known = {a["agent_id"] for a in AGENTS}
    assert len({r["event_type"] for r in RULES}) == len(RULES)
    for rule in RULES:
        assert set(rule["primary_agents"]) <= known
        assert rule["priority"] in {"P0", "P1", "P2", "P3", "P4"}
        assert rule["cannot_directly_trigger_live_order"] is True
