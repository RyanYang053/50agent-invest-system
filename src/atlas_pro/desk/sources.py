"""Where data comes from: SEC EDGAR, bundled samples, and an optional price quote.

Only the hosts listed in ``HOSTS`` are ever contacted, always over HTTPS, and
redirects are not followed. SEC responses are cached in ``~/.atlas`` (or
``ATLAS_HOME``) because one company file is several megabytes.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import threading
import time
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .valuation import Price

HOSTS = frozenset({"data.sec.gov", "www.sec.gov", "api.tiingo.com", "query1.finance.yahoo.com"})
MAX_BYTES = 60_000_000
CACHE_SECONDS = 12 * 3600
ENV_NAMES = (
    "SEC_USER_AGENT",
    "TIINGO_API_KEY",
    "ATLAS_MODEL",
    "ATLAS_BASE_URL",
    "ATLAS_API_KEY",
    "OLLAMA_HOST",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "DEEPSEEK_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
)
TICKER = re.compile(r"[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?")
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


class SourceError(RuntimeError):
    """A data problem the user can act on. The message says how."""


def home() -> Path:
    return Path(os.environ.get("ATLAS_HOME") or Path.home() / ".atlas")


def load_env(folder: Path | None = None) -> list[str]:
    """Read known names from ``.env``. Real environment variables always win."""
    path = (folder or Path.cwd()) / ".env"
    loaded = []
    if not path.is_file():
        return loaded
    # A folder's .env must not redirect a key that came from your own environment.
    keyed = bool(os.environ.get("ATLAS_API_KEY"))
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*(?:export\s+)?([A-Z_]+)\s*=\s*(.*)$", line)
        if not match or match[1] not in ENV_NAMES or os.environ.get(match[1]):
            continue
        value = match[2].strip()
        if value[:1] in "\"'" and value[:1]:
            value = value[1:].split(value[0], 1)[0]
        else:
            value = re.split(r"(?:^|\s)#", value, maxsplit=1)[0].strip()
        if value and not (keyed and match[1] == "ATLAS_BASE_URL"):
            os.environ[match[1]] = value
            loaded.append(match[1])
    return loaded


def saved_contact() -> str:
    try:
        return str(json.loads((home() / "config.json").read_text(encoding="utf-8")).get("contact", ""))
    except (OSError, ValueError):
        return ""


def save_contact(contact: str) -> Path:
    if not EMAIL.fullmatch(contact.split()[-1] if contact.split() else ""):
        raise SourceError("That does not look like an email address.")
    path = home() / "config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"contact": contact}, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def contact() -> str:
    return os.environ.get("SEC_USER_AGENT", "").strip() or saved_contact()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_lock = threading.Lock()
_last_call: dict[str, float] = {}


def get_json(url: str, headers: dict[str, str] | None = None, *, attempts: int = 3, timeout: float = 30.0):
    """GET JSON from an allowed host. System proxy settings are respected."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS or parts.port or parts.username:
        raise SourceError(f"Refusing to contact {parts.hostname or 'an unknown host'}.")
    opener = build_opener(_NoRedirect())
    for attempt in range(1, attempts + 1):
        with _lock:  # SEC allows ten requests a second; stay well under it.
            wait = 0.2 - (time.monotonic() - _last_call.get(parts.hostname, 0.0))
            if wait > 0:
                time.sleep(wait)
            _last_call[parts.hostname] = time.monotonic()
        try:
            request = Request(url, headers={"Accept": "application/json", "Accept-Encoding": "gzip", **(headers or {})})
            with opener.open(request, timeout=timeout) as response:
                stream = (
                    gzip.GzipFile(fileobj=response) if response.headers.get("Content-Encoding") == "gzip" else response
                )
                body = stream.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise SourceError(f"{parts.hostname} sent more data than expected.")
            return json.loads(body)
        except HTTPError as error:
            code = error.code
            error.close()
            if code not in (429, 500, 502, 503, 504) or attempt == attempts:
                raise SourceError(_explain(parts.hostname, code)) from None
        except (URLError, TimeoutError, OSError) as error:
            if attempt == attempts:
                raise SourceError(
                    f"Could not reach {parts.hostname} ({getattr(error, 'reason', error)}). Bundled samples work offline: {', '.join(samples())}."
                ) from None
        except ValueError:
            raise SourceError(f"{parts.hostname} did not return JSON.") from None
        time.sleep(2 ** (attempt - 1))
    raise AssertionError("unreachable")


def _explain(host: str, code: int) -> str:
    if host.endswith("sec.gov") and code == 403:
        return "SEC refused the request (403). It requires a real contact email: run `atlas setup`. It also blocks an address for about ten minutes after too many requests."
    if code == 404:
        return f"{host} has no data for that company (404)."
    if code in (401, 403):
        return f"{host} rejected the credentials ({code})."
    return f"{host} answered with error {code}."


# --- company data -------------------------------------------------------------


def samples() -> list[str]:
    folder = files("atlas_pro").joinpath("desk", "samples")
    return sorted(p.name.removesuffix(".json.gz") for p in folder.iterdir() if p.name.endswith(".json.gz"))


def load_sample(ticker: str) -> dict:
    if ticker.upper() not in samples():
        raise SourceError(
            f"No bundled sample for {ticker}. Samples: {', '.join(samples())}. For any other US company, run `atlas setup` once to turn on live SEC data."
        )
    raw = files("atlas_pro").joinpath("desk", "samples", f"{ticker.upper()}.json.gz").read_bytes()
    return json.loads(gzip.decompress(raw))


def _cached(name: str, max_age: float) -> dict | None:
    path = home() / "cache" / f"{name}.json.gz"
    try:
        if time.time() - path.stat().st_mtime <= max_age:
            return json.loads(gzip.decompress(path.read_bytes()))
    except (OSError, ValueError, EOFError):
        pass
    return None


def _store(name: str, data) -> None:
    """Best effort: a read-only home directory only costs a second download."""
    try:
        folder = home() / "cache"
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / f"{name}.{os.getpid()}.tmp"
        temporary.write_bytes(gzip.compress(json.dumps(data).encode(), 6))
        temporary.replace(folder / f"{name}.json.gz")
    except OSError:
        pass


def clean_ticker(text: str) -> str:
    ticker = text.strip().upper().lstrip("$")
    if not TICKER.fullmatch(ticker):
        raise SourceError(f"{text!r} is not a US ticker. Examples: AAPL, BRK-B.")
    return ticker


def find_cik(ticker: str, agent: str) -> int:
    table = _cached("tickers", 7 * 86400)
    if table is None:
        table = get_json("https://www.sec.gov/files/company_tickers.json", {"User-Agent": agent})
        _store("tickers", table)
    wanted = ticker.replace(".", "-")
    for row in table.values():
        if str(row.get("ticker", "")).upper().replace(".", "-") == wanted:
            return int(row["cik_str"])
    raise SourceError(
        f"SEC lists no company with ticker {ticker}. Atlas covers companies that file 10-Ks with the SEC."
    )


def load_company(ticker: str, *, sample: bool = False, refresh: bool = False) -> tuple[dict, str]:
    """Return the SEC company facts and a sentence saying where they came from."""
    ticker = clean_ticker(ticker)
    if sample:
        return load_sample(ticker), f"Bundled sample of SEC data for {ticker}"
    agent = contact()
    if not agent:
        hint = (
            f" Or try the bundled sample: atlas research {ticker} --sample."
            if ticker in samples()
            else f" Or try a bundled sample: atlas research {samples()[0]} --sample."
        )
        raise SourceError(
            "SEC asks every client for a contact email. Run `atlas setup` once, or set SEC_USER_AGENT." + hint
        )
    agent = agent if " " in agent else f"atlas-research {agent}"
    cik = find_cik(ticker, agent)
    name = f"CIK{cik:010d}"
    data = None if refresh else _cached(name, CACHE_SECONDS)
    if data is None:
        data = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/{name}.json", {"User-Agent": agent}, timeout=60)
        if not isinstance(data, dict) or "facts" not in data:
            raise SourceError("SEC returned an unexpected company file.")
        _store(name, data)
    return data, "SEC EDGAR company facts"


# --- prices -------------------------------------------------------------------


def fetch_quote(ticker: str) -> Price:
    """Latest close from Tiingo when a key is set, else a delayed Yahoo quote.

    Yahoo's endpoint is unofficial and may stop working or refuse a request, so
    it is only used when you ask for a quote.
    """
    ticker = clean_ticker(ticker).replace(".", "-")
    key = os.environ.get("TIINGO_API_KEY")
    try:
        if key:
            rows = get_json(
                f"https://api.tiingo.com/tiingo/daily/{quote(ticker)}/prices", {"Authorization": f"Token {key}"}
            )
            return _price(rows[-1]["close"], "Tiingo end-of-day close", str(rows[-1]["date"])[:10])
        body = get_json(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker)}?range=1d&interval=1d",
            {"User-Agent": "Mozilla/5.0"},
        )
        meta = body["chart"]["result"][0]["meta"]
        if meta.get("currency") != "USD":
            raise SourceError(f"The quote for {ticker} is in {meta.get('currency')}, not USD.")
        day = datetime.fromtimestamp(int(meta["regularMarketTime"]), UTC).date().isoformat()
        return _price(meta["regularMarketPrice"], "Yahoo Finance, delayed, unofficial", day)
    except (KeyError, IndexError, TypeError, ValueError):
        raise SourceError(f"No usable quote for {ticker}. Pass one yourself with --price.") from None


def _price(value, source: str, asof: str) -> Price:
    number = float(value)
    if not 0 < number < 1e7:
        raise ValueError("price out of range")
    return Price(number, source, asof)
