"""The ``atlas`` command."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import webbrowser
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from zoneinfo import ZoneInfoNotFoundError

from ..runtime import ModelCallError
from . import llm
from .agents import roster
from .checker import check_text
from .compare import compare, render_compare
from .facts import UnsupportedCompany
from .html import REPO, render_html
from .report import Report, _painter, render_markdown, render_text, research, to_dict, use_color
from .sources import SourceError, contact, load_env, samples, save_contact

DEMO = ("NVDA", 180.0)
EXAMPLES = """examples:
  atlas demo                                       real filings, bundled, no setup
  atlas research NVDA --price 180 --html nvda.html
  atlas research AAPL --quote --model ollama:qwen3  add memos from a local model
  atlas check AAPL "Revenue was $450B in 2025"     check numbers against SEC filings
  atlas compare AAPL=270 GOOGL=300 NVDA=180
  atlas web                                        the same in your browser
"""

# Tools for specialists. Each keeps its own --help.
LAB = {
    "bench": ("bench_runner", "run a locked numeric model evaluation"),
    "certify": ("certify_cli", "regrade external model evaluations"),
    "core": ("core_service", "certified research runtime: readiness, macro refresh, screening, single roles"),
    "daily-bars": ("daily_bars", "ingest daily IEX price bars"),
    "empirical": ("public_empirical", "reference regressions on public data"),
    "evolution": ("skill_evolution", "propose and review skill changes"),
    "financebench": ("financebench_atlas", "retrieval audit on FinanceBench"),
    "financebench-reference": ("financebench_reference", "FinanceBench reference scores"),
    "l6": ("l6_acceptance", "acceptance evidence report"),
    "maintenance": ("maintenance", "daily maintenance run"),
    "market-study": ("market_strategy", "fixed historical allocation study"),
    "memory": ("memory_cli", "reviewed agent memory"),
    "oss": ("oss_cli", "import artifacts from external engines"),
    "paired-bench": ("paired_bench", "compare one role with many"),
    "paper": ("paper_cli", "operator-only Alpaca paper account"),
    "public-audit": ("public_acceptance", "public filing and retrieval checks"),
    "quant": ("quant_train", "rolling model training"),
    "reference": ("external_references", "private reference snapshots"),
    "risk-calibration": ("risk_calibration", "historical VaR and ES calibration"),
    "role-pack": ("employee_packs", "a role's procedures and sources"),
    "role-review": ("role_review_cli", "import signed role reviews"),
    "screen": ("pipeline", "screen a universe from SEC filings"),
    "shadow": ("shadow_cli", "forward shadow experiments"),
    "smoke": ("smoke", "offline check of the certified runtime"),
    "tail-challenge": ("tail_models", "thick-tail risk models"),
    "workflow": ("workflow", "research packet workflow"),
}


def _positive(text: str) -> float:
    value = float(text)
    if not 0 < value < 1e7:
        raise argparse.ArgumentTypeError("must be a positive number")
    return value


def _rate(text: str) -> float:
    """Accept 9, 9% or 0.09 for nine percent."""
    value = float(text.rstrip("%"))
    value = value / 100 if text.endswith("%") or abs(value) >= 1 else value
    if not -0.5 <= value <= 1:
        raise argparse.ArgumentTypeError("must be a percentage such as 9%")
    return value


def _date(text: str) -> str:
    from datetime import date

    return date.fromisoformat(text).isoformat()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="atlas",
        description="Fifty research agents read a company's SEC filings and show what its share price has to believe.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"atlas {_version()}")
    commands = parser.add_subparsers(dest="command", metavar="command")

    def add(name: str, help_text: str, **kwargs) -> argparse.ArgumentParser:
        return commands.add_parser(
            name, help=help_text, description=help_text[0].upper() + help_text[1:] + ".", **kwargs
        )

    def outputs(p: argparse.ArgumentParser) -> None:
        p.add_argument("--html", type=Path, metavar="FILE", help="write the interactive report")
        p.add_argument("--md", type=Path, metavar="FILE", help="write a Markdown report")
        p.add_argument("--json", action="store_true", help="print everything as JSON instead of text")
        p.add_argument("--open", action="store_true", help="open the HTML report in your browser")

    p = add("research", "research one US company")
    p.add_argument("ticker")
    money = p.add_mutually_exclusive_group()
    money.add_argument("--price", type=_positive, help="share price in USD")
    money.add_argument(
        "--quote",
        action="store_true",
        help="look the price up: Tiingo if TIINGO_API_KEY is set, else Yahoo (unofficial)",
    )
    p.add_argument("--sample", action="store_true", help=f"use bundled SEC data ({', '.join(samples())}); no network")
    p.add_argument("--asof", type=_date, metavar="YYYY-MM-DD", help="use only filings available on that day")
    p.add_argument("--refresh", action="store_true", help="ignore the 12-hour cache")
    p.add_argument("--growth", type=_rate, help="your first-year revenue growth, for example 12%%")
    p.add_argument("--margin", type=_rate, help="your year-10 operating margin, for example 30%%")
    p.add_argument("--wacc", type=_rate, help="your cost of capital, for example 9%%")
    p.add_argument(
        "--model",
        metavar="PROVIDER[:MODEL]",
        help=f"add fact-checked memos written by a model: {', '.join(llm.PROVIDERS)}",
    )
    p.add_argument(
        "--panel",
        default="core",
        help="core (6 analysts), full (13), or agent IDs such as A033,A101; the CIO always sums up",
    )
    outputs(p)

    p = add("demo", f"see a full report on {DEMO[0]} from bundled SEC data, offline")
    outputs(p)

    p = add("check", "check the numbers in a text against SEC filings")
    p.add_argument("ticker")
    p.add_argument("text", nargs="?", help="the text; leave out to read a file or standard input")
    p.add_argument("-f", "--file", type=Path)
    p.add_argument("--sample", action="store_true", help="use bundled SEC data")
    p.add_argument("--json", action="store_true")

    p = add("compare", "compare two to eight companies")
    p.add_argument("companies", nargs="+", metavar="TICKER[=PRICE]")
    p.add_argument("--sample", action="store_true", help="use bundled SEC data")
    p.add_argument("--quote", action="store_true", help="look up prices you do not give")
    p.add_argument("--md", action="store_true", help="print a Markdown table")

    p = add("agents", "list the 50 agents, or show one")
    p.add_argument("agent_id", nargs="?")
    p.add_argument("--json", action="store_true")

    p = add("web", "open the desk in your browser")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--quote", action="store_true", help="look up a price when you do not type one")
    p.add_argument("--no-open", action="store_true")

    add("mcp", "serve the desk to Claude, Cursor and other MCP clients over stdio")
    p = add("setup", "save the contact email SEC requires, and show what is configured")
    p.add_argument("--email", help="skip the question")
    p = add("tour", "guided tour of the valuation, risk, backtest and audit engines on made-up data")
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p = add(
        "lab",
        "specialist tools",
        epilog="tools:\n" + "\n".join(f"  {k:<23} {v[1]}" for k, v in LAB.items()),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("tool", nargs="?", choices=sorted(LAB), metavar="tool")
    p.add_argument("rest", nargs=argparse.REMAINDER)
    return parser


def _version() -> str:
    try:
        return version("atlas-investment-os-research")
    except PackageNotFoundError:
        return "unknown"


def _say(text: str) -> None:
    print(text, file=sys.stderr)


def _deliver(report: Report, args: argparse.Namespace) -> int:
    if args.json:
        print(json.dumps(to_dict(report), indent=2, allow_nan=False))
    else:
        print(render_text(report, color=use_color()))
    target = args.html or (Path(f"atlas-{report.ticker}.html") if args.open else None)
    if target:
        _write(target, render_html(report))
        if args.open:
            webbrowser.open(target.resolve().as_uri())
    if args.md:
        _write(args.md, render_markdown(report))
    return 0


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    _say(f"Wrote {path}")


def cmd_research(args: argparse.Namespace) -> int:
    if args.model:
        llm.check_ready(args.model)
    panel = {"core": llm.CORE_PANEL, "full": llm.FULL_PANEL}.get(args.panel) or tuple(
        i.strip().upper() for i in args.panel.split(",") if i.strip()
    )
    report = research(
        args.ticker, sample=args.sample, price=args.price, quote=args.quote, asof=args.asof, refresh=args.refresh,
        wacc=args.wacc, growth=args.growth, margin=args.margin,
    )  # fmt: skip
    if args.model:
        _say(f"Asking {args.model}: {len(panel)} analysts, then the CIO. Only filing figures and your price are sent.")

        def progress(memo: llm.Memo) -> None:
            _say(f"  {memo.role}: " + (memo.error or f"{len(memo.claims)} claims kept, {len(memo.struck)} struck"))

        report.panel = llm.run_panel(report.desk, args.model, panel=panel, on_memo=progress)
        spent = report.panel.tokens
        _say(f"  Used {spent[0]:,} input and {spent[1]:,} output tokens.")
    return _deliver(report, args)


def cmd_demo(args: argparse.Namespace) -> int:
    report = research(DEMO[0], sample=True, price=DEMO[1], price_source="example price, not a quote")
    args.html = args.html or Path("atlas-demo.html")
    code = _deliver(report, args)
    _say(
        f"Open {args.html} for the interactive version. Other samples: {', '.join(samples())}. Live data for any US company: atlas setup"
    )
    return code


def cmd_check(args: argparse.Namespace) -> int:
    """Exit 1 when a number is wrong, so scripts and CI can use it."""
    if args.text and args.file:
        raise SourceError("Give either a text or a file, not both.")
    text = args.text or (args.file.read_text(encoding="utf-8") if args.file else sys.stdin.read())
    report = research(args.ticker, sample=args.sample)
    book = report.desk.book
    verdicts = check_text(text, book)
    wrong = sum(v.status == "wrong" for v in verdicts)
    if args.json:
        rows = [
            {
                "text": v.number.text,
                "result": v.status,
                "filed": v.filed or None,
                "fact": v.fact.id if v.fact else None,
                "filing": book.filing_url(v.fact.accession) if v.fact and v.fact.accession else None,
                "reason": v.reason or None,
            }
            for v in verdicts
        ]
        print(json.dumps({"company": book.name, "wrong": wrong, "numbers": rows}, indent=2))
        return 1 if wrong else 0
    paint = _painter(use_color())
    look = {
        "ok": ("ok   ", "positive"),
        "close": ("close", "neutral"),
        "wrong": ("WRONG", "negative"),
        "unchecked": ("  ?  ", "dim"),
    }
    print(f"\n{paint(book.name, 'bold')}: {len(verdicts)} numbers against SEC filings\n")
    for v in verdicts:
        word, style = look[v.status]
        said = v.number.text.ljust(16)
        if v.fact and v.status != "unchecked":
            detail = f"filed: {v.filed}  ({v.fact.label.lower()}, {v.fact.period})"
        else:
            detail = paint(v.reason, "dim")
        print(f"  {paint(word, style)}  {said} {detail}")
    right = sum(v.status in ("ok", "close") for v in verdicts)
    print(f"\n  {right} right, {wrong} wrong, {len(verdicts) - right - wrong} not checked.\n")
    return 1 if wrong else 0


def cmd_compare(args: argparse.Namespace) -> int:
    pairs = []
    for item in args.companies:
        ticker, _, price = item.partition("=")
        try:
            pairs.append((ticker, _positive(price) if price else None))
        except (ValueError, argparse.ArgumentTypeError):
            raise SourceError(f"{item!r}: write a price as TICKER=123.45.") from None
    print(render_compare(compare(pairs, sample=args.sample, quote=args.quote), markdown=args.md))
    return 0


def cmd_agents(args: argparse.Namespace) -> int:
    people = roster()
    if args.agent_id:
        people = [p for p in people if p["id"] == args.agent_id.upper()]
        if not people:
            raise SourceError(f"No agent {args.agent_id}. Run `atlas agents` for the list.")
    if args.json:
        print(json.dumps(people, indent=2))
    elif args.agent_id:
        p = people[0]
        print(
            f"{p['id']} {p['role']}\nTeam:           {p['team']}\nMethod:         {p['method']}\nDeliverable:    {p['deliverable']}\nMust not:       {p['critical_failure']}\nTested against: {p['challenge_case']}"
        )
    else:
        team = None
        for p in people:
            if p["team"] != team:
                team = p["team"]
                print(f"\n{team}")
            print(f"  {p['id']}  {p['role']}")
        print("\nShow one: atlas agents A033")
    return 0


def cmd_web(args: argparse.Namespace) -> int:
    from .server import make_server

    try:
        server = make_server(args.port, quote=args.quote)
    except OSError:
        raise SourceError(f"Port {args.port} is in use. Try: atlas web --port {args.port + 1}") from None
    address = f"http://localhost:{server.server_address[1]}"
    _say(f"Atlas is at {address} (this computer only). Press Ctrl+C to stop.")
    if not args.no_open:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _say("\nStopped.")
    finally:
        server.server_close()
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp import serve

    serve()
    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    email = args.email
    if email is None and sys.stdin.isatty() and not contact():
        print(
            "SEC asks everyone who downloads filings by program for a contact email.\nIt is stored on this computer and sent only to sec.gov."
        )
        email = input("Email: ").strip()
    if email:
        print(f"Saved to {save_contact(email)}")
    ready = {"SEC filings": bool(contact()), "Tiingo prices": bool(os.environ.get("TIINGO_API_KEY"))}
    ready |= {
        f"{name} models": bool(os.environ.get(key))
        for name, (_, key, _) in llm.PROVIDERS.items()
        if key and name != "custom"
    }
    print("\nConfigured (values are never shown):")
    for name, yes in ready.items():
        print(f"  {'yes' if yes else 'no ':<4}{name}")
    print(
        "\nEverything except SEC filings is optional. Keys are read from the environment or a .env file in this folder."
    )
    return 0


def _run_module(module: str, name: str, rest: list[str]) -> int:
    sys.argv = [name, *rest]
    try:
        return int(importlib.import_module(f"atlas_pro.{module}").main() or 0)
    except ModuleNotFoundError as error:
        if (error.name or "").startswith("atlas_pro"):
            raise
        missing = error.name
    except ZoneInfoNotFoundError:  # Windows has no time zone database of its own
        missing = "tzdata"
    _say(
        f"atlas: {name} needs the {missing} package. Install the specialist tools: "
        f"pip install 'atlas-investment-os-research[lab] @ git+{REPO}'"
    )
    return 2


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # Windows consoles default to a legacy code page
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args, extra = parser.parse_known_args(argv)
    if extra and args.command == "check" and args.text is None and len(extra) == 1 and not extra[0].startswith("-"):
        args.text = extra[0]  # Python 3.11 loses an optional positional that follows an option
    elif extra:
        parser.error(f"unrecognized arguments: {' '.join(extra)}")
    load_env()
    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "tour":
        return _run_module("showcase", "atlas tour", args.rest)
    if args.command == "lab":
        if not args.tool:
            parser.parse_args(["lab", "--help"])
        return _run_module(LAB[args.tool][0], f"atlas lab {args.tool}", args.rest)
    try:
        return globals()[f"cmd_{args.command}"](args)
    except (SourceError, UnsupportedCompany, ModelCallError) as error:
        _say(f"atlas: {error}")
        return 2
    except FileNotFoundError as error:
        _say(f"atlas: no such file: {error.filename}")
        return 2
    except BrokenPipeError:  # for example `atlas agents | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
