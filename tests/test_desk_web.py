"""The HTML report, local web server, MCP server and command line."""

import base64
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import threading
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode

import pytest

from atlas_pro.desk import cli, mcp, server
from atlas_pro.desk.checker import check_text
from atlas_pro.desk.html import _asset, check_section, render_html
from atlas_pro.desk.report import research
from atlas_pro.desk.sources import samples

NOW = "2026-12-01"


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.chdir(tmp_path)


def report(ticker="NVDA", price=180.0):
    return research(ticker, sample=True, price=price, asof=NOW)


# --- report page --------------------------------------------------------------


@pytest.mark.parametrize("ticker", samples())
def test_page_is_self_contained_and_every_citation_resolves(ticker):
    page = render_html(report(ticker))
    data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)[1])
    assert set(re.findall(r'data-fact="([^"]+)"', page)) <= set(data["facts"])
    assert (
        not re.search(r'(?:src|href)="(?!https://www\.sec\.gov/|https://github\.com/|/|#)', page)
        and "@import" not in page
    )
    assert page.count('class="seat ') == 50 and "null</" not in page and ">None<" not in page
    digest = base64.b64encode(hashlib.sha256(_asset("report.js").encode()).digest()).decode()
    assert f"sha256-{digest}" in page and "default-src &#x27;none&#x27;" in page


def test_company_names_cannot_inject_markup():
    r = report()
    r.desk.book.name = "</script><script>alert(1)</script>"
    page = render_html(r)
    assert "<script>alert(1)" not in page and page.count("<script") == 2


def test_page_without_price_or_valuation():
    assert "Add a price" in render_html(report(price=None))
    r = report()
    r.desk.valuation.withheld = "Reason given."
    assert "No valuation" in render_html(r) and "Reason given." in render_html(r)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_browser_model_equals_the_python_model():
    script = _asset("report.js")
    functions = script[script.index("const fade") : script.index("window.atlas")]
    for ticker in samples():
        v = report(ticker, 60.0).desk.valuation
        plan = {
            k: {
                "growth": d["first_year_growth"],
                "margin": d["final_margin"],
                "terminal": d["terminal_growth"],
                "wacc": v.shared["wacc"],
            }
            for k, d in v.drivers.items()
        }
        code = f"{functions};const m={json.dumps(v.shared)},p={json.dumps(plan)};console.log(JSON.stringify([valuePerShare(m,p.bear),valuePerShare(m,p.base),valuePerShare(m,p.bull),impliedGrowth(m,p.base,60)]))"
        bear, base, bull, implied = json.loads(
            subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True, timeout=30).stdout
        )
        assert base == pytest.approx(v.values["base"], rel=1e-9), ticker
        assert implied == (None if v.implied_growth is None else pytest.approx(v.implied_growth, abs=1e-9)), ticker
        # Outer cases start from their own first-year margin only in the base plan, so they agree too.
        assert (bear, bull) == (pytest.approx(v.values["bear"], rel=1e-9), pytest.approx(v.values["bull"], rel=1e-9)), (
            ticker
        )


def test_fact_check_section_escapes_and_corrects():
    r = report("AAPL")
    text = "<b>Revenue</b> was $450B in 2025."
    html = check_section(r, text, check_text(text, r.desk.book))
    assert "&lt;b&gt;Revenue" in html and '<mark class="wrong"' in html and "$416.16B" in html
    assert "No numbers" in check_section(r, "Nothing here.", [])


# --- local server ---------------------------------------------------------------


@pytest.fixture
def web():
    running = server.make_server(0)
    threading.Thread(target=running.serve_forever, daemon=True).start()
    port = running.server_address[1]

    def ask(method, path, body=None, headers=None):
        link = HTTPConnection("127.0.0.1", port, timeout=20)
        link.request(method, path, body, headers or {})
        answer = link.getresponse()
        return answer.status, answer.read().decode()

    yield ask
    running.shutdown()
    running.server_close()


def test_server_pages(web):
    assert web("GET", "/")[0] == 200
    status, page = web("GET", "/report?ticker=nvda&price=180")
    assert status == 200 and "NVIDIA" in page
    status, page = web(
        "POST",
        "/check",
        urlencode({"ticker": "AAPL", "text": "Revenue was $450B in 2025."}),
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 200 and "1 wrong" in page
    assert web("GET", "/nope")[0] == 404


@pytest.mark.parametrize(
    "query",
    [
        "ticker=ZZZZ",
        "ticker=<script>alert(1)</script>",
        "",
        "ticker=AAPL&price=abc",
        "ticker=AAPL&price=-1",
        "ticker=AAPL&price=nan",
    ],
)
def test_server_explains_bad_input(web, query):
    status, page = web("GET", f"/report?{query.replace('<', '%3C')}")
    assert status == 400 and 'role="alert"' in page and "<script>alert" not in page


def test_server_refuses_other_sites(web):
    assert web("GET", "/", headers={"Host": "evil.com"})[0] == 403
    assert web("POST", "/check", "ticker=AAPL&text=x", {"Origin": "https://evil.com"})[0] == 403
    assert web("GET", "/report?ticker=AAPL", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403


# --- MCP ------------------------------------------------------------------------


def rpc(method, params=None, ident=1):
    return {"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}}


def call(name, **arguments):
    result = mcp.handle(rpc("tools/call", {"name": name, "arguments": arguments}))["result"]
    return result["isError"], result["content"][0]["text"]


def test_mcp_session_over_streams():
    lines = [
        rpc("initialize", {"protocolVersion": "2025-03-26"}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        rpc("tools/list", ident=2),
        rpc("nope", ident=3),
    ]
    out = io.StringIO()
    mcp.serve(io.StringIO("\n".join(map(json.dumps, lines)) + "\nnot json\n"), out)
    start, tools, unknown, broken = map(json.loads, out.getvalue().splitlines())
    assert start["result"]["protocolVersion"] == "2025-03-26"
    assert len(tools["result"]["tools"]) == 5 and all(
        t["annotations"]["readOnlyHint"] for t in tools["result"]["tools"]
    )
    assert unknown["error"]["code"] == -32601 and broken["error"]["code"] == -32700


def test_mcp_tools():
    failed, text = call("fact_check", ticker="AAPL", text="Revenue was $450B in 2025.")
    assert not failed and json.loads(text)["wrong"] == 1
    assert "NVIDIA" in call("research_company", ticker="NVDA", price=180)[1]
    assert json.loads(call("research_company", ticker="NVDA", detail="full")[1])["can_trade"] is False
    assert "AAPL" in call("compare_companies", tickers=["AAPL", "MA"], prices={"aapl": 270})[1]
    assert "A033" in call("list_agents")[1]
    plan = dict(
        revenue=1000,
        growth=[0.05] * 5,
        margin=[0.2] * 5,
        tax=0.21,
        da_rate=0.04,
        capex_rate=0.05,
        nwc_rate=0.1,
        wacc=0.09,
        terminal_growth=0.025,
        net_debt=200,
        diluted_shares=100,
        price=20,
    )
    assert json.loads(call("dcf", **plan)[1])["implied"]["status"] == "SOLVED"


def test_mcp_tool_errors_are_results_not_crashes():
    assert call("research_company", ticker="ZZZZ")[0] and call("research_company")[0] and call("dcf", revenue=1)[0]
    assert "error" in mcp.handle(rpc("tools/call", {"name": "place_order"}))


# --- command line -----------------------------------------------------------------


def test_demo_writes_a_report(capsys):
    assert cli.main(["demo"]) == 0
    assert "NVIDIA" in capsys.readouterr().out and "example price" in Path("atlas-demo.html").read_text(
        encoding="utf-8"
    )


def test_research_outputs(capsys):
    assert (
        cli.main(
            [
                "research",
                "aapl",
                "--sample",
                "--price",
                "270",
                "--html",
                "out/a.html",
                "--md",
                "out/a.md",
                "--json",
                "--growth",
                "12",
                "--margin",
                "30%",
                "--wacc",
                "0.085",
            ]
        )
        == 0
    )
    data = json.loads(capsys.readouterr().out)
    assert data["valuation"]["shared"]["wacc"] == 0.085 and data["valuation"]["drivers"]["base"][
        "first_year_growth"
    ] == pytest.approx(0.12)
    assert Path("out/a.html").exists() and Path("out/a.md").read_text(encoding="utf-8").startswith("# Apple")


def test_check_exit_code_says_whether_something_is_wrong(capsys, monkeypatch):
    assert cli.main(["check", "AAPL", "--sample", "Revenue was $416B in 2025."]) == 0
    assert cli.main(["check", "AAPL", "--sample", "--json", "Revenue was $450B in 2025."]) == 1
    monkeypatch.setattr(sys, "stdin", io.StringIO("Revenue was $450B in 2025."))
    assert cli.main(["check", "AAPL", "--sample"]) == 1
    assert "filed: $416.16B" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["research", "AAPL"], "atlas setup"),
        (["research", "AAPL", "--sample", "--model", "nope"], "Unknown provider"),
        (["compare", "AAPL", "--sample"], "two to eight"),
        (["compare", "AAPL=x", "MA", "--sample"], "TICKER=123.45"),
        (["agents", "A999"], "No agent"),
        (["check", "AAPL", "--sample", "-f", "missing.txt"], "no such file"),
        (["setup", "--email", "nope"], "email"),
    ],
)
def test_mistakes_get_one_clear_line(argv, message, capsys):
    assert cli.main(argv) == 2
    err = capsys.readouterr().err
    assert message in err and "Traceback" not in err and err.count("\n") == 1


def test_every_lab_tool_answers_help_or_names_the_missing_package(capsys):
    for name in cli.LAB:
        try:
            code = cli.main(["lab", name, "--help"])
        except SystemExit as stop:
            assert stop.code == 0 and f"atlas lab {name}" in capsys.readouterr().out, name
        else:
            assert code == 2 and "[lab]" in capsys.readouterr().err, name


def test_text_may_follow_an_option_and_unknown_options_are_errors(capsys):
    assert cli.main(["check", "AAPL", "--sample", "Revenue was $416B in 2025."]) == 0
    with pytest.raises(SystemExit):
        cli.main(["research", "AAPL", "--sample", "--pirce", "3"])
    assert "--pirce" in capsys.readouterr().err
