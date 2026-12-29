"""``atlas mcp``: the desk as tools for Claude, Cursor and any other MCP client.

A small stdio server for the Model Context Protocol with no dependencies. Every
tool is read-only. Set ``SEC_USER_AGENT`` (or run ``atlas setup``) for live data;
without it the tools serve the bundled samples.
"""

from __future__ import annotations

import json
import sys
from importlib.metadata import PackageNotFoundError, version
from typing import TextIO

from ..research import dcf, reverse_dcf
from .agents import roster
from .checker import check_text
from .compare import compare, render_compare
from .facts import UnsupportedCompany
from .report import render_text, research, to_dict
from .sources import SourceError, contact, samples

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
TICKER = {"type": "string", "description": "US ticker, for example AAPL"}
PRICE = {
    "type": "number",
    "exclusiveMinimum": 0,
    "description": "Current share price in USD. Needed for any judgement about value.",
}

TOOLS = [
    {
        "name": "research_company",
        "description": "Read a US company's SEC filings and return its financial record, a three-case DCF, the growth its price implies, accounting red flags and the votes of 50 research agents. Every number has a source.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": TICKER,
                "price": PRICE,
                "asof": {"type": "string", "description": "YYYY-MM-DD. Use only filings available on that day."},
                "detail": {
                    "type": "string",
                    "enum": ["summary", "full"],
                    "description": "summary is readable text; full is JSON with every fact and its filing link",
                },
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "fact_check",
        "description": "Check the financial figures in a text about one US company against its SEC filings. Use it on your own draft before you state figures. Returns each number as ok, close, wrong (with the filed value) or unchecked.",
        "inputSchema": {
            "type": "object",
            "properties": {"ticker": TICKER, "text": {"type": "string", "maxLength": 20000}},
            "required": ["ticker", "text"],
        },
    },
    {
        "name": "compare_companies",
        "description": "Compare two to eight US companies on growth, margins, return on capital, valuation and implied growth.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tickers": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 8},
                "prices": {
                    "type": "object",
                    "additionalProperties": {"type": "number"},
                    "description": "Share price by ticker, in USD",
                },
            },
            "required": ["tickers"],
        },
    },
    {
        "name": "dcf",
        "description": "Value a company from your own assumptions with a tested free-cash-flow model. Money in USD millions, shares in millions, rates as decimals. If price is given, also returns the constant growth rate that price implies.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "revenue": {"type": "number"},
                "growth": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 3,
                    "maxItems": 15,
                    "description": "Growth for each forecast year",
                },
                "margin": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Operating margin for each forecast year",
                },
                "tax": {"type": "number"},
                "da_rate": {"type": "number", "description": "Depreciation as a share of revenue"},
                "capex_rate": {"type": "number", "description": "Capital expenditure as a share of revenue"},
                "nwc_rate": {"type": "number", "description": "Working capital needed per dollar of new revenue"},
                "wacc": {"type": "number"},
                "terminal_growth": {"type": "number"},
                "net_debt": {"type": "number"},
                "diluted_shares": {"type": "number"},
                "price": PRICE,
            },
            "required": [
                "revenue",
                "growth",
                "margin",
                "tax",
                "da_rate",
                "capex_rate",
                "nwc_rate",
                "wacc",
                "terminal_growth",
                "net_debt",
                "diluted_shares",
            ],
        },
    },
    {
        "name": "list_agents",
        "description": "List the 50 research agents with their team, method and deliverable.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]
for _tool in TOOLS:
    _tool["annotations"] = {"readOnlyHint": True, "openWorldHint": _tool["name"] not in ("dcf", "list_agents")}


def _sample() -> bool:
    return not contact()


def _run_dcf(price: float | None = None, **given) -> str:
    years = len(given["growth"])
    plan = given | {k: [given[k]] * years for k in ("da_rate", "capex_rate", "nwc_rate")}
    result = {"valuation": dcf(**plan)}
    if price is not None:
        result["implied"] = reverse_dcf(price, plan)
    return json.dumps(result, indent=2)


def _fact_check(ticker: str, text: str) -> str:
    report = research(ticker, sample=_sample())
    book = report.desk.book
    rows = [
        {
            "text": v.number.text,
            "result": v.status,
            **({"filed": v.filed, "fact": v.fact.id, "period_end": v.fact.end} if v.fact else {}),
            **({"filing": book.filing_url(v.fact.accession)} if v.fact and v.fact.accession else {}),
            **({"reason": v.reason} if v.reason else {}),
        }
        for v in check_text(text[:20000], book)
    ]
    return json.dumps(
        {"company": book.name, "wrong": sum(r["result"] == "wrong" for r in rows), "numbers": rows}, indent=2
    )


def call_tool(name: str, arguments: dict) -> str:
    if name == "research_company":
        report = research(
            arguments["ticker"], sample=_sample(), price=arguments.get("price"), asof=arguments.get("asof")
        )
        return json.dumps(to_dict(report)) if arguments.get("detail") == "full" else render_text(report).strip()
    if name == "fact_check":
        return _fact_check(arguments["ticker"], arguments["text"])
    if name == "compare_companies":
        prices = {k.upper(): v for k, v in (arguments.get("prices") or {}).items()}
        return render_compare(
            compare([(t, prices.get(t.strip().upper())) for t in arguments["tickers"]], sample=_sample())
        )
    if name == "dcf":
        return _run_dcf(**arguments)
    if name == "list_agents":
        return "\n".join(f"{p['id']} {p['role']} ({p['team']}): {p['method']}" for p in roster())
    raise KeyError(name)


def handle(message: dict) -> dict | None:
    """Answer one JSON-RPC message. Notifications get no answer."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in message:
        return None
    method, params = message.get("method"), message.get("params") or {}
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    if method == "initialize":
        asked = params.get("protocolVersion")
        try:
            release = version("atlas-investment-os-research")
        except PackageNotFoundError:
            release = "0"
        live = (
            "live SEC data"
            if contact()
            else f"bundled samples only ({', '.join(samples())}); set SEC_USER_AGENT to an email for live SEC data"
        )
        return reply | {
            "result": {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "atlas", "title": "Atlas research desk", "version": release},
                "instructions": f"Figures for US companies from SEC filings, using {live}. Before stating figures about a company from memory, check them with fact_check. Results are research, not investment advice.",
            }
        }
    if method == "ping":
        return reply | {"result": {}}
    if method == "tools/list":
        return reply | {"result": {"tools": TOOLS}}
    if method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments") or {}
        if name not in {t["name"] for t in TOOLS}:
            return reply | {"error": {"code": -32602, "message": f"Unknown tool: {name}"}}
        try:
            text, failed = call_tool(name, arguments), False
        except (SourceError, UnsupportedCompany, ValueError) as error:
            text, failed = str(error), True
        except (KeyError, TypeError) as error:
            text, failed = f"Missing or unexpected argument: {error}", True
        except Exception as error:  # one bad call must not end the session
            print(f"atlas mcp: {type(error).__name__}: {error}", file=sys.stderr)
            text, failed = "The tool failed. Details are in the server log.", True
        return reply | {"result": {"content": [{"type": "text", "text": text}], "isError": failed}}
    return reply | {"error": {"code": -32601, "message": f"Unknown method: {method}"}}


def serve(source: TextIO | None = None, target: TextIO | None = None) -> None:
    source, target = source or sys.stdin, target or sys.stdout
    for line in source:
        if not line.strip():
            continue
        try:
            answer = handle(json.loads(line))
        except ValueError:
            answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        if answer is not None:
            target.write(json.dumps(answer) + "\n")
            target.flush()
