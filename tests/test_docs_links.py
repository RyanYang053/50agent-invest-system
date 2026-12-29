"""Relative links in the Markdown docs must point at files that exist."""

import re
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = sorted([*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *(ROOT / ".github").rglob("*.md")])
LINK = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|(?:src|href|srcset)=\"([^\"]+)\"")


def _relative_targets(text):
    for match in LINK.finditer(text):
        target = match.group(1) or match.group(2)
        if re.match(r"[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            continue
        yield target


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: str(p.relative_to(ROOT)))
def test_relative_links_resolve(doc):
    broken = []
    for target in _relative_targets(doc.read_text(encoding="utf-8")):
        path = unquote(target.split("#", 1)[0])
        if path and not (doc.parent / path).exists():
            broken.append(target)
    assert not broken, f"{doc.name}: broken links {broken}"


def test_agent_catalog_is_current():
    """docs/agents.md is generated: run scripts/agent_catalog.py after changing an agent."""
    import runpy

    script = runpy.run_path(str(ROOT / "scripts" / "agent_catalog.py"))
    assert (ROOT / "docs" / "agents.md").read_text(encoding="utf-8") == script["catalog"]()


def test_readme_commands_exist():
    from atlas_pro.desk.cli import build_parser

    known = set(build_parser()._subparsers._group_actions[0].choices)
    for name in ("README.md", "README.zh-CN.md", "docs/faq.md", "docs/extending.md", "docs/how-it-works.md"):
        used = set(re.findall(r"^atlas ([a-z]+)|`atlas ([a-z]+)", (ROOT / name).read_text(encoding="utf-8"), re.M))
        assert {a or b for a, b in used} <= known, name
