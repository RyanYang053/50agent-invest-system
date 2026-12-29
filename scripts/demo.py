from __future__ import annotations
import argparse
import html
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STYLE = "body{background:#101827;color:#e6edf7;font:16px/1.55 system-ui,sans-serif;margin:0}main{max-width:1000px;margin:auto;padding:44px 24px}h1{font-size:clamp(28px,4vw,44px);margin:0}h2{margin-top:32px}p{color:#aebcd0}section,pre{background:#19263a;border:1px solid #33455f;border-radius:12px;padding:18px;overflow:auto}table{width:100%;border-collapse:collapse;text-align:left}td,th{padding:8px 12px;border-bottom:1px solid #33455f}th{color:#9dbce5}pre{white-space:pre-wrap;overflow-wrap:anywhere}small{color:#a7e3ce;font-weight:700}"


def esc(v):
    return html.escape(str(v), quote=True)


def table(headers, rows):
    return (
        "<section><table><thead><tr>"
        + "".join("<th>" + esc(x) + "</th>" for x in headers)
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join("<td>" + esc(x) + "</td>" for x in row) + "</tr>" for row in rows)
        + "</tbody></table></section>"
    )


def write_report(path, title, summary, body):
    document = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src &apos;none&apos;; style-src &apos;unsafe-inline&apos;; base-uri &apos;none&apos;; form-action &apos;none&apos;"><title>'
        + esc(title)
        + "</title><style>"
        + STYLE
        + "</style></head><body><main><small>SYNTHETIC RESEARCH DEMO</small><h1>"
        + esc(title)
        + "</h1><p>"
        + esc(summary)
        + "</p>"
        + body
        + "<p>Fixture data only. No investment recommendation or live performance claim.</p></main></body></html>"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(document, encoding="utf-8")
    print(f"Report: {path.resolve()}")


def output_path():
    parser = argparse.ArgumentParser(description="Generate a local fixture-based HTML preview.")
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args().output


import json
import subprocess
import sys


def main():
    out = output_path()
    run = subprocess.run([sys.executable, "-m", "atlas_pro"], cwd=ROOT, capture_output=True, text=True, timeout=120)
    roles = json.loads((ROOT / "config" / "50 agent manifest.json").read_text(encoding="utf-8"))
    rows = [(r["agent_id"], r["team"], r["role"], r["data_scope"], r["primary_model"]) for r in roles]
    from atlas_pro.showcase import render_text, run as run_tour

    body = "<h2>Guided tour: real engines on synthetic inputs</h2><pre>" + esc(render_text(run_tour())) + "</pre>"
    body += (
        "<h2>Offline integration result</h2><p>Exit status: "
        + esc(run.returncode)
        + "</p><pre>"
        + esc(run.stdout + run.stderr)
        + "</pre>"
    )
    body += (
        "<h2>Registered roles ("
        + str(len(rows))
        + ")</h2><p>Catalog only, not a live execution trace. Expand a team to inspect its configured roles.</p>"
    )
    for team in sorted({row[1] for row in rows}):
        group = [row for row in rows if row[1] == team]
        body += (
            "<details><summary>"
            + esc(team)
            + " ("
            + str(len(group))
            + ")</summary>"
            + table(["ID", "Team", "Role", "Scope", "Configured model"], group)
            + "</details>"
        )
    write_report(out, "Atlas research explorer", "Offline smoke output and role manifest from this checkout.", body)
    return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
