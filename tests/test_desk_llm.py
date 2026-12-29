"""Model memos: request shapes, reply handling and the gate that strikes false claims."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from atlas_pro.desk import llm
from atlas_pro.desk.html import render_html
from atlas_pro.desk.report import render_markdown, render_text, research, to_dict
from atlas_pro.runtime import ModelCallError

GOOD = {"claim": "Revenue reached $416.16B in the last fiscal year.", "evidence": ["revenue.FY2025"]}
REPLY = {
    "headline": "A strong business.",
    "claims": [
        GOOD,
        {"claim": "Revenue reached $500B.", "evidence": ["revenue.FY2025"]},
        {"claim": "Margins are wide.", "evidence": ["made_up.FY2025"]},
        {"claim": "Services are growing.", "evidence": []},
        {"claim": "Investors should buy the stock now.", "evidence": ["revenue.FY2025"]},
        {"claim": "Net income was $112.01B.", "evidence": ["revenue.FY2025"]},
        "not an object",
    ],
    "open_questions": ["What are customers paying for?"],
}


@pytest.fixture
def report():
    return research("AAPL", sample=True, price=270, asof="2026-12-01")


def answer(reply):
    return lambda provider, model, system, user: (reply if isinstance(reply, str) else json.dumps(reply), 1000, 100)


def test_only_supported_claims_survive_and_the_rest_are_shown(report):
    report.panel = llm.run_panel(report.desk, "openai:test", panel=("A033",), call=answer(REPLY))
    chair, memo = report.panel.memos
    assert chair.agent_id == "A011" and [c.text for c in memo.claims] == [GOOD["claim"]]
    reasons = " | ".join(s.reason for s in memo.struck)
    for expected in (
        "$500B not found",
        "do not exist: made_up.FY2025",
        "cites nothing",
        "trading advice",
        "$112.01B not found",
    ):
        assert expected in reasons
    assert report.panel.tokens == (2000, 200)
    for text in (render_text(report), render_markdown(report), render_html(report)):
        assert "Revenue reached $500B." in text and GOOD["claim"] in text
    assert to_dict(report)["panel"]["claims_struck"] == 10


def test_headlines_are_checked_too(report):
    panel = llm.run_panel(
        report.desk, "openai:test", panel=("A033",), call=answer({**REPLY, "headline": "Worth $999 a share."})
    )
    assert panel.memos[1].headline == "" and any("headline" in s.reason for s in panel.memos[1].struck)


@pytest.mark.parametrize("reply", ["", "Sure! Here is my memo.", "[]", '{"claims": "none"}'])
def test_unusable_replies_become_errors_not_crashes(reply, report):
    panel = llm.run_panel(report.desk, "openai:test", panel=("A033", "A101"), call=answer(reply))
    assert len(panel.memos) == 2 and all(m.error and not m.claims for m in panel.memos)


def test_one_failing_analyst_does_not_stop_the_others(report):
    def call(provider, model, system, user):
        if "Red Team" in system:
            raise ModelCallError("openai answered 429: slow down")
        return json.dumps({"headline": "Fine.", "claims": [GOOD], "open_questions": []}), 1, 1

    panel = llm.run_panel(report.desk, "openai:test", panel=("A033", "A101"), call=call)
    assert [bool(m.error) for m in panel.memos] == [False, False, True]


def test_the_chair_only_sees_claims_that_passed(report):
    seen = {}

    def call(provider, model, system, user):
        if "CIO Orchestrator" in system:
            seen["chair"] = user
        return json.dumps(REPLY), 1, 1

    llm.run_panel(report.desk, "openai:test", panel=("A033",), call=call)
    assert GOOD["claim"] in seen["chair"] and "$500B" not in seen["chair"]


def test_the_sheet_holds_only_filing_facts_and_fits_a_local_model(report):
    sheet = llm.sheet_text(report.desk, llm.fact_sheet(report.desk))
    assert "revenue.FY2025 | Revenue | $416.16B" in sheet and "| _" not in sheet and "\n_" not in sheet
    assert len(sheet) < 16_000  # about 5,000 tokens


def test_request_shapes(monkeypatch):
    for _, key, _ in llm.PROVIDERS.values():
        if key:
            monkeypatch.setenv(key, "secret")
    monkeypatch.setenv("ATLAS_BASE_URL", "http://localhost:1234/v1/")
    url, headers, body = llm.build_request("anthropic", "claude-opus-5-6", "sys", "user")
    assert (
        url == "https://api.anthropic.com/v1/messages"
        and headers["x-api-key"] == "secret"
        and "Authorization" not in headers
    )
    assert (
        body["output_config"]["format"]["type"] == "json_schema"
        and body["system"] == "sys"
        and body["max_tokens"] >= 16000
    )
    assert not {"temperature", "top_p", "thinking"} & set(body)
    url, headers, body = llm.build_request("openai", "m", "sys", "user")
    assert "max_completion_tokens" in body and headers == {"Authorization": "Bearer secret"}
    url, headers, body = llm.build_request("ollama", "qwen3", "sys", "user")
    assert (
        url == "http://localhost:11434/api/chat"
        and headers == {}
        and body["options"]["num_ctx"] >= 16000
        and body["stream"] is False
    )
    assert llm.build_request("custom", "m", "s", "u")[0] == "http://localhost:1234/v1/chat/completions"


def test_model_names_and_missing_setup(monkeypatch):
    assert llm.parse_model("ollama:qwen3:8b") == ("ollama", "qwen3:8b")
    assert llm.parse_model("Anthropic") == ("anthropic", "claude-opus-5-6")
    for spec in ("nope", "ollama", "openrouter:"):
        with pytest.raises(ModelCallError):
            llm.parse_model(spec)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ModelCallError, match="OPENAI_API_KEY is not set"):
        llm.check_ready("openai")
    monkeypatch.setenv("ATLAS_BASE_URL", "http://example.com/v1")
    with pytest.raises(ModelCallError, match="https"):
        llm.check_ready("custom:m")


@pytest.mark.parametrize(
    ("provider", "data", "expected"),
    [
        (
            "anthropic",
            {
                "stop_reason": "end_turn",
                "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "hi"}],
                "usage": {"input_tokens": 3, "cache_read_input_tokens": 4, "output_tokens": 5},
            },
            ("hi", 7, 5),
        ),
        (
            "openai",
            {
                "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 5},
            },
            ("hi", 7, 5),
        ),
        (
            "ollama",
            {"message": {"content": "hi"}, "done_reason": "stop", "prompt_eval_count": 7, "eval_count": 5},
            ("hi", 7, 5),
        ),
    ],
)
def test_replies(provider, data, expected):
    assert llm.read_reply(provider, data) == expected


@pytest.mark.parametrize(
    ("provider", "data", "message"),
    [
        ("anthropic", {"stop_reason": "refusal", "content": []}, "declined"),
        ("anthropic", {"stop_reason": "max_tokens", "content": []}, "cut off"),
        ("openai", {"choices": [{"message": {"content": "x"}, "finish_reason": "length"}]}, "cut off"),
        ("ollama", {"message": {"content": "x"}, "done_reason": "length"}, "cut off"),
        ("openai", {"error": "?"}, "unexpected"),
    ],
)
def test_bad_replies_say_what_happened(provider, data, message):
    with pytest.raises(ModelCallError, match=message):
        llm.read_reply(provider, data)


class Fake(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append((self.path, self.headers.get("Authorization"), body))
        if body["model"] == "broken":
            self.send_response(401)
            reply = {"error": {"message": "Incorrect API key provided: sk-abc123456789"}}
        else:
            self.send_response(200)
            text = json.dumps({"headline": "Fine.", "claims": [GOOD], "open_questions": []})
            reply = (
                {"message": {"content": text}, "done_reason": "stop"}
                if "/api/chat" in self.path
                else {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}
            )
        raw = json.dumps(reply).encode()
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


@pytest.fixture
def fake_server(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("OLLAMA_HOST", address)
    monkeypatch.setenv("ATLAS_BASE_URL", address + "/v1")
    monkeypatch.setenv("ATLAS_API_KEY", "local-key")
    # A proxy setting must not capture calls to this computer.
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    Fake.seen.clear()
    yield server
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(
    ("spec", "path", "auth"),
    [("ollama:qwen3", "/api/chat", None), ("custom:my-model", "/v1/chat/completions", "Bearer local-key")],
)
def test_a_full_panel_over_http(spec, path, auth, report, fake_server):
    panel = llm.run_panel(report.desk, spec, panel=("A033",))
    assert panel.kept == 2 and panel.struck == 0 and not any(m.error for m in panel.memos)
    assert [(p, a) for p, a, _ in Fake.seen] == [(path, auth)] * 2


def test_provider_errors_are_explained_without_leaking_keys(fake_server):
    with pytest.raises(ModelCallError) as error:
        llm.call_model("custom", "broken", "s", "u")
    assert "401" in str(error.value) and "Incorrect API key" in str(error.value) and "sk-abc" not in str(error.value)
