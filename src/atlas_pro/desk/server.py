"""``atlas web``: the desk in your browser, served only to this computer."""

from __future__ import annotations

import sys
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from .checker import check_text
from .facts import UnsupportedCompany
from .html import check_section, esc, page, render_html
from .report import DISCLAIMER, research
from .sources import SourceError, contact, samples

MAX_FORM = 60_000
EXAMPLE = (
    "Apple reported revenue of $416.2 billion in fiscal 2025, up 6.4%. Net income was $105 billion and gross margin reached 46.9%. "
    "Free cash flow came in at roughly $99 billion, and operating margin was 35% in 2025."
)


def start_page(message: str = "", *, ticker: str = "", text: str = EXAMPLE, result: str = "") -> str:
    live = bool(contact())
    note = (
        "Live SEC data is on: any US-listed company that files 10-Ks works."
        if live
        else f"Only the bundled samples work until you run <code>atlas setup</code>: {', '.join(samples())}."
    )
    picks = "".join(f'<a href="/report?{urlencode({"ticker": t, "sample": 1})}">{t}</a>' for t in samples())
    alert = (
        f'<p class="story" role="alert" style="color:var(--bad);margin-top:14px">{esc(message)}</p>' if message else ""
    )
    lead = (
        '<div class="lead"><p class="say">What does the price have to believe?</p>'
        '<p class="story">Enter a US ticker and a share price. Fifty agents read the filings, value the business and tell you what growth the market is paying for.</p>'
        f'{alert}<form class="ask" action="/report" method="get"><div class="line"><label>Ticker<input type="text" name="ticker" required maxlength="10" autocapitalize="characters" spellcheck="false" '
        f'value="{esc(ticker)}" placeholder="NVDA"></label><label>Share price, USD<input type="number" name="price" min="0" step="any" inputmode="decimal" placeholder="optional"></label>'
        f'<button class="go">Run the desk</button></div></form><p class="soft small" style="margin-top:14px">{note}</p><div class="picks">{picks}</div></div>'
    )
    form = (
        '<section><h2>Check numbers against SEC filings</h2><p class="intro">Paste an answer from a chatbot, an article or a post. Wrong figures are struck out and replaced by the filed value.</p>'
        '<form class="ask" action="/check" method="post"><label>Company<input type="text" name="ticker" required maxlength="10" value="'
        f'{esc(ticker or "AAPL")}"></label><label>Text<textarea name="text" maxlength="{MAX_FORM // 3}" required>{esc(text)}</textarea></label><div><button class="go">Check the numbers</button></div></form></section>'
    )
    top = '<header class="top"><a href="/"><b>Atlas</b></a><span>Running on this computer only</span></header><main>'
    body = top + (result + form if result else lead + form) + f"</main><footer><p>{esc(DISCLAIMER)}</p></footer>"
    return page("Atlas", body, forms=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "atlas"
    sys_version = ""

    def __init__(self, *args, options: dict, **kwargs):
        self.options = options
        super().__init__(*args, **kwargs)

    def log_message(self, *args) -> None:
        pass

    def _send(self, body: str, status: int = 200) -> None:
        raw = body.encode()
        self.send_response(status)
        for name, value in (
            ("Content-Type", "text/html; charset=utf-8"),
            ("Content-Length", str(len(raw))),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("X-Frame-Options", "DENY"),
        ):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(raw)

    def _allowed(self) -> bool:
        """Reject other hosts and cross-site posts, so a web page you visit cannot drive this server."""
        port = self.server.server_address[1]
        names = {f"{h}:{port}" for h in ("127.0.0.1", "localhost", "[::1]")}
        origin = self.headers.get("Origin")
        if (
            self.headers.get("Host") in names
            and (origin in (None, "null") or urlsplit(origin).netloc in names)
            and self.headers.get("Sec-Fetch-Site", "none") in ("none", "same-origin")
        ):
            return True
        self._send(page("Atlas", "<main><p>Refused.</p></main>"), 403)
        return False

    def _research(self, form: dict, **extra):
        ticker = form.get("ticker", "")
        sample = form.get("sample") == "1" or not contact()
        price = form.get("price", "").strip()
        try:
            number = float(price) if price else None
        except ValueError:
            raise SourceError(f"{price!r} is not a price.") from None
        if number is not None and not 0 < number < 1e7:
            raise SourceError("The price must be a positive number.")
        return research(
            ticker,
            sample=sample,
            price=number,
            quote=number is None and not sample and self.options.get("quote", False),
            **extra,
        )

    def do_GET(self) -> None:
        if not self._allowed():
            return
        url = urlsplit(self.path)
        form = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            self._send(start_page())
        elif url.path == "/report":
            self._guard(form, lambda: render_html(self._research(form), home="/"))
        else:
            self._send(start_page("That page does not exist."), 404)

    def do_POST(self) -> None:
        if not self._allowed():
            return
        size = int(self.headers.get("Content-Length") or 0)
        if urlsplit(self.path).path != "/check" or not 0 < size <= MAX_FORM * 3:
            self._send(start_page("That page does not exist, or the text is too long."), 404)
            return
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(size).decode("utf-8", "replace")).items()}
        text = form.get("text", "").replace("\r\n", "\n")

        def checked() -> str:
            report = self._research(form)
            return start_page(
                ticker=report.ticker, text=text, result=check_section(report, text, check_text(text, report.desk.book))
            )

        self._guard(form, checked)

    def _guard(self, form: dict, build) -> None:
        try:
            self._send(build())
        except (SourceError, UnsupportedCompany) as error:
            self._send(start_page(str(error), ticker=form.get("ticker", "")), 400)
        except BrokenPipeError:
            pass
        except Exception as error:  # the page must say something useful; details go to the terminal
            print(f"atlas web: {type(error).__name__}: {error}", file=sys.stderr)
            self._send(
                start_page("Something went wrong while building that report. See the terminal for details."), 500
            )


def make_server(port: int = 8765, **options) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, options=options))
    server.daemon_threads = True
    return server
