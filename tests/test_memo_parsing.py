"""How the research runtime treats real-world model replies (no network)."""

import json

import pytest

from atlas_pro.runtime import ModelCallError, ResearchModelRunner, memo_json
from atlas_pro.skill_contracts import contract, task_id

MEMO = {
    "claims": [{"claim": "Revenue grew 8%.", "evidence_ids": ["doc-1"]}],
    "uncertainties": ["Single-period evidence."],
    "countercase": "Growth may be cyclical.",
}


@pytest.mark.parametrize(
    "raw",
    [
        json.dumps(MEMO),
        "```json\n" + json.dumps(MEMO, indent=2) + "\n```",
        "  ```\n" + json.dumps(MEMO) + "\n```\n",
    ],
)
def test_memo_json_accepts_plain_or_single_fence(raw):
    assert memo_json(raw) == MEMO


@pytest.mark.parametrize(
    "raw, code",
    [
        ("", "EMPTY_MODEL_OUTPUT"),
        ("Here is the memo: " + json.dumps(MEMO), "MODEL_OUTPUT_NOT_JSON"),
        ('```json\n{"claims": [\n```', "MODEL_OUTPUT_NOT_JSON"),
        (json.dumps(MEMO) + "\nHope this helps!", "MODEL_OUTPUT_NOT_JSON"),
    ],
)
def test_memo_json_rejects_prose_and_partial_output(raw, code):
    with pytest.raises(ModelCallError, match=code):
        memo_json(raw)


ROLE_ID = "A011"


class Gateway:
    def __init__(self):
        self.roles = {
            ROLE_ID: {
                "agent_id": ROLE_ID,
                "role": "CIO Orchestrator",
                "data_scope": "public_only",
                "minimum_effort": "medium",
            }
        }
        self.registry = {"mock": {"provider": "anthropic", "model_id": "mock-model"}}

    def select_and_reserve(self, **_):
        return {"status": "RESERVED", "model": "mock"}


class Index:
    def search(self, *_args, **_kwargs):
        return [{"doc_id": "doc-1", "text": "Synthetic filing: revenue up 8%."}]


def _run(text, stop_reason="end_turn"):
    seen = {}

    def transport(provider, body):
        seen["provider"], seen["body"] = provider, body
        return {
            "model": "mock-model",
            "stop_reason": stop_reason,
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": 10, "output_tokens": 10},
        }

    out = ResearchModelRunner(Gateway(), Index(), transport).run(
        role_id=ROLE_ID,
        task_set=task_id(ROLE_ID),
        request_id="t",
        security_id="FICTIONAL:ACME",
        query=contract(ROLE_ID)["research_query"],
        at="2026-11-23T18:00:00Z",
    )
    return out, seen


def test_fenced_anthropic_reply_is_accepted_and_request_is_current():
    out, seen = _run("```json\n" + json.dumps(MEMO) + "\n```")
    assert out["status"] == "UNVERIFIED_RESEARCH_MEMO" and out["can_trade"] is False
    body = seen["body"]
    assert seen["provider"] == "anthropic"
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"]["effort"] in {"low", "medium", "high"}
    assert "budget_tokens" not in json.dumps(body) and "temperature" not in body


@pytest.mark.parametrize(
    "stop_reason, detail",
    [
        ("max_tokens", "MODEL_OUTPUT_TRUNCATED"),
        ("refusal", "MODEL_REFUSED"),
        ("pause_turn", "INCOMPLETE_MODEL_OUTPUT"),
    ],
)
def test_incomplete_replies_are_rejected_with_a_readable_code(stop_reason, detail):
    out, _ = _run(json.dumps(MEMO), stop_reason)
    assert out["status"] == "MODEL_OUTPUT_REJECTED"
    assert out["detail"] == detail


def test_uncited_or_invented_sources_are_rejected():
    bad = MEMO | {"claims": [{"claim": "x", "evidence_ids": ["not-retrieved"]}]}
    out, _ = _run(json.dumps(bad))
    assert out["status"] == "MODEL_OUTPUT_REJECTED" and out["detail"] == "UNSUPPORTED_CITATION"
