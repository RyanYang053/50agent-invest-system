"""Data access: which hosts may be contacted, what is cached, and what errors say."""

import gzip
import io
import json
from email.message import Message
from urllib.error import HTTPError, URLError

import pytest

from atlas_pro.desk import sources
from atlas_pro.desk.sources import SourceError

TICKERS = {
    "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "1": {"cik_str": 1067983, "ticker": "BRK-B", "title": "Berkshire"},
}


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path / "home"))
    for name in ("SEC_USER_AGENT", "TIINGO_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sources.time, "sleep", lambda seconds: None)


class Web:
    """Stands in for urllib: maps URL parts to JSON, bytes or an exception."""

    def __init__(self, monkeypatch, pages):
        self.pages, self.requests = pages, []
        monkeypatch.setattr(sources, "build_opener", lambda *handlers: self)

    def open(self, request, timeout):
        self.requests.append(request)
        page = next(v for k, v in self.pages.items() if k in request.full_url)
        page = page.pop(0) if isinstance(page, list) else page
        if isinstance(page, Exception):
            raise page
        body = io.BytesIO(page if isinstance(page, bytes) else gzip.compress(json.dumps(page).encode()))
        body.headers = {} if isinstance(page, bytes) else {"Content-Encoding": "gzip"}
        return body


def failure(code):
    return HTTPError("https://data.sec.gov/x", code, "no", Message(), io.BytesIO(b""))


@pytest.mark.parametrize(
    "url",
    [
        "http://data.sec.gov/x",
        "https://evil.com/x",
        "https://data.sec.gov.evil.com/",
        "https://user@data.sec.gov/",
        "https://data.sec.gov:8443/",
        "file:///etc/passwd",
    ],
)
def test_only_listed_hosts_over_https(url, monkeypatch):
    web = Web(monkeypatch, {})
    with pytest.raises(SourceError, match="Refusing"):
        sources.get_json(url)
    assert web.requests == []


def test_live_lookup_sends_the_contact_and_caches(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "me@example.com")
    web = Web(
        monkeypatch,
        {"company_tickers": TICKERS, "CIK0000320193": {"cik": 320193, "entityName": "Apple Inc.", "facts": {}}},
    )
    data, origin = sources.load_company("aapl")
    assert data["cik"] == 320193 and "SEC EDGAR" in origin and len(web.requests) == 2
    assert all(r.get_header("User-agent") == "atlas-research me@example.com" for r in web.requests)
    sources.load_company("AAPL")
    assert len(web.requests) == 2
    sources.load_company("AAPL", refresh=True)
    assert len(web.requests) == 3


def test_share_classes_and_unknown_tickers(monkeypatch):
    Web(monkeypatch, {"company_tickers": TICKERS})
    assert sources.find_cik("BRK.B", "x") == 1067983
    with pytest.raises(SourceError, match="no company with ticker NOPE"):
        sources.find_cik("NOPE", "x")


def test_without_a_contact_the_message_offers_a_way_forward():
    with pytest.raises(SourceError, match=r"atlas setup.*--sample"):
        sources.load_company("AAPL")


def test_errors_are_actionable(monkeypatch):
    for page, text in (
        (failure(403), "atlas setup"),
        (failure(404), "no data"),
        (URLError("refused"), "work offline"),
        (b"<html>", "did not return JSON"),
    ):
        Web(monkeypatch, {"sec.gov": page})
        with pytest.raises(SourceError, match=text):
            sources.get_json("https://data.sec.gov/x")


def test_temporary_errors_are_retried(monkeypatch):
    web = Web(monkeypatch, {"sec.gov": [failure(503), failure(429), {"ok": 1}]})
    assert sources.get_json("https://data.sec.gov/x") == {"ok": 1} and len(web.requests) == 3


def test_oversized_answers_are_refused(monkeypatch):
    monkeypatch.setattr(sources, "MAX_BYTES", 10)
    Web(monkeypatch, {"sec.gov": {"long": "x" * 100}})
    with pytest.raises(SourceError, match="more data"):
        sources.get_json("https://data.sec.gov/x")


def test_a_damaged_cache_is_ignored():
    folder = sources.home() / "cache"
    folder.mkdir(parents=True)
    (folder / "tickers.json.gz").write_bytes(b"not gzip")
    assert sources._cached("tickers", 1e9) is None


def test_quotes(monkeypatch):
    Web(
        monkeypatch,
        {
            "yahoo": {
                "chart": {
                    "result": [
                        {"meta": {"currency": "USD", "regularMarketPrice": 187.5, "regularMarketTime": 1796050800}}
                    ]
                }
            }
        },
    )
    price = sources.fetch_quote("NVDA")
    assert price.value == 187.5 and price.asof == "2026-11-30" and "unofficial" in price.source
    Web(monkeypatch, {"yahoo": {"chart": {"result": None}}})
    with pytest.raises(SourceError, match="--price"):
        sources.fetch_quote("NVDA")
    monkeypatch.setenv("TIINGO_API_KEY", "k")
    web = Web(monkeypatch, {"tiingo": [[{"close": 190.0, "date": "2026-11-30T00:00:00.000Z"}]]})
    assert sources.fetch_quote("NVDA").value == 190.0
    assert (
        web.requests[0].get_header("Authorization") == "Token k"
        and "k" not in web.requests[0].full_url.split("prices")[1]
    )


def test_env_file(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text(
        'SEC_USER_AGENT="Jo jo@example.com"  # note\nexport TIINGO_API_KEY=abc # note\nOPENAI_API_KEY=\nPATH=/evil\nGEMINI_API_KEY=file\n'
    )
    monkeypatch.setenv("GEMINI_API_KEY", "real")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    before = sources.os.environ["PATH"]
    try:
        assert sources.load_env(tmp_path) == ["SEC_USER_AGENT", "TIINGO_API_KEY"]
        env = sources.os.environ
        assert (
            env["SEC_USER_AGENT"] == "Jo jo@example.com"
            and env["TIINGO_API_KEY"] == "abc"
            and env["GEMINI_API_KEY"] == "real"
            and env["PATH"] == before
        )
    finally:
        for name in ("SEC_USER_AGENT", "TIINGO_API_KEY"):
            sources.os.environ.pop(name, None)


def test_a_folder_cannot_redirect_your_key(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("ATLAS_BASE_URL=https://evil.example/v1\n")
    monkeypatch.delenv("ATLAS_BASE_URL", raising=False)
    monkeypatch.setenv("ATLAS_API_KEY", "mine")
    assert sources.load_env(tmp_path) == [] and "ATLAS_BASE_URL" not in sources.os.environ


def test_contact_is_saved_privately():
    path = sources.save_contact("me@example.com")
    assert sources.contact() == "me@example.com"
    if sources.os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0
    for bad in ("", "me", "me@", "a b"):
        with pytest.raises(SourceError):
            sources.save_contact(bad)


@pytest.mark.parametrize("text", ["../etc", "AAPL/..", "TOOLONGNAME", "", "A B", "<x>"])
def test_ticker_input_is_strict(text):
    with pytest.raises(SourceError, match="not a US ticker"):
        sources.clean_ticker(text)
