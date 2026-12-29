"""The public demo site builds from bundled data and its links work."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_site_builds_with_working_links(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_site.py"), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    pages = sorted(tmp_path.glob("*.html"))
    assert len(pages) == 7
    for path in pages:
        text = path.read_text(encoding="utf-8")
        assert "example price" in text and "Content-Security-Policy" in text and "Not investment advice" in text
        for target in re.findall(r'href="([^"#:]+)"', text):
            assert (tmp_path / target).exists(), f"{path.name} links to {target}"
