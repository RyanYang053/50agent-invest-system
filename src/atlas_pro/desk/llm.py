"""Optional model-written memos that may only say what the filings support.

Each analyst gets the same fact sheet and its own brief, and must answer in JSON
with a citation on every claim. Then code, not another model, decides what
survives. A claim is struck out when it cites a fact that does not exist, states
a number none of its cited facts contain, or gives trading advice. Struck claims
stay visible in the report with the reason.

Only the fact sheet is sent: figures from public filings, values derived from
them, and the share price you entered. Works with hosted APIs, any
OpenAI-compatible server, and local models through Ollama.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from ..runtime import ModelCallError, memo_json
from .agents import Desk, roster
from .checker import check_claim, find_numbers, matches
from .facts import Fact
from .sources import _NoRedirect

CORE_PANEL = ("A031", "A033", "A035", "A052", "A101", "A103")
FULL_PANEL = ("A031", "A032", "A033", "A034", "A035", "A044", "A051", "A052", "A053", "A054", "A101", "A102", "A103")
CHAIR = "A011"
MAX_OUTPUT = 16_000

# name -> (endpoint, key variable, default model). Defaults can be overridden with provider:model.
PROVIDERS: dict[str, tuple[str, str, str]] = {
    "anthropic": ("https://api.anthropic.com/v1/messages", "ANTHROPIC_API_KEY", "claude-opus-5-6"),
    "openai": ("https://api.openai.com/v1/chat/completions", "OPENAI_API_KEY", "gpt-6.2-sol"),
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "GEMINI_API_KEY",
        "gemini-3.8-flash",
    ),
    "deepseek": ("https://api.deepseek.com/chat/completions", "DEEPSEEK_API_KEY", "deepseek-flash"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY", ""),
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", ""),
    "ollama": ("", "", ""),
    "custom": ("", "ATLAS_API_KEY", ""),
}

SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"claim": {"type": "string"}, "evidence": {"type": "array", "items": {"type": "string"}}},
                "required": ["claim", "evidence"],
                "additionalProperties": False,
            },
        },
        "open_questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "claims", "open_questions"],
    "additionalProperties": False,
}

RULES = """You are one analyst on an investment research desk. Your role: {role}.
Method: {method}
Deliverable: {deliverable}
Avoid this failure: {critical_failure}

You will receive a fact sheet taken from SEC filings. Each line is: fact ID | meaning | value.

Rules, enforced by a program after you answer:
- Use only facts on the sheet. You have no other data about this company, and what you remember may be out of date.
- Every claim lists the IDs of the facts it rests on, copied exactly.
- Every number you write must be the value of a fact you cite in that claim, written as on the sheet. Do not calculate new numbers. Describe comparisons in words.
- A claim that breaks these rules is deleted and shown to the reader as rejected.
- Do not recommend buying, selling, holding or a price target.
- Put what the sheet cannot answer in open_questions.

Write for a smart reader who is not a finance professional. Three to six claims, one or two sentences each, most important first. The headline is one sentence without numbers.
Reply with one JSON object: {{"headline": string, "claims": [{{"claim": string, "evidence": [string]}}], "open_questions": [string]}}"""

CHAIR_EXTRA = """
You are writing last. You also receive the claims from the other analysts that passed the fact check. Say where they agree, name the most important disagreement, and state what would change the conclusion. Cite the same fact IDs."""

ADVICE = re.compile(
    r"\b(?:you|investors|we) should (?:buy|sell|hold|short|avoid)\b|\bprice target\b|\b(?:strong )?(?:buy|sell) (?:rating|recommendation)\b|\brecommend (?:buying|selling|a buy|a sell)\b",
    re.I,
)


@dataclass(frozen=True)
class Claim:
    text: str
    evidence: tuple[str, ...]


@dataclass(frozen=True)
class Struck:
    text: str
    reason: str


@dataclass
class Memo:
    agent_id: str
    role: str
    headline: str = ""
    claims: list[Claim] = field(default_factory=list)
    struck: list[Struck] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    error: str = ""
    tokens_in: int = 0
    tokens_out: int = 0


@dataclass
class Panel:
    model: str
    memos: list[Memo]

    @property
    def kept(self) -> int:
        return sum(len(m.claims) for m in self.memos)

    @property
    def struck(self) -> int:
        return sum(len(m.struck) for m in self.memos)

    @property
    def tokens(self) -> tuple[int, int]:
        return sum(m.tokens_in for m in self.memos), sum(m.tokens_out for m in self.memos)


# --- the fact sheet -----------------------------------------------------------

YEARLY = (
    "revenue", "gross_margin", "operating_income", "operating_margin", "net_income", "free_cash_flow", "revenue_growth",
    "roic", "capex_intensity", "sbc_ratio", "total_debt", "liquid_assets",
)  # fmt: skip


def fact_sheet(desk: Desk) -> list[Fact]:
    """The facts a model may use: five years of key lines, everything current, and the valuation."""
    book, chosen = desk.book, {}
    for name in YEARLY:
        for fact in book.series(name, 5):
            chosen[fact.id] = fact
    for fact in book.facts.values():
        if fact.period in (book.current, "latest") and not fact.id.startswith("_"):
            chosen[fact.id] = fact
    for name in ("piotroski", "altman_z", "beneish_m"):
        if fact := desk.fact(name):
            chosen[fact.id] = fact
    return list(chosen.values())


def sheet_text(desk: Desk, facts: list[Fact]) -> str:
    lines = [f"Company: {desk.book.name} ({desk.book.ticker}). Current period: {desk.book.current}."]
    lines += [f"{f.id} | {f.label}{f' ({f.note})' if f.note else ''} | {f.text()}" for f in facts]
    return "\n".join(lines)


# --- judging replies ----------------------------------------------------------


def judge(reply: dict, facts: dict[str, Fact], memo: Memo) -> Memo:
    """Sort a parsed reply into claims that hold and claims that do not."""
    if not isinstance(reply, dict) or not isinstance(reply.get("claims"), list):
        raise ModelCallError("REPLY_HAS_NO_CLAIMS")
    for item in reply["claims"][:12]:
        if not isinstance(item, dict) or not isinstance(item.get("claim"), str) or not item["claim"].strip():
            continue
        text = " ".join(item["claim"].split())
        ids = (
            [i for i in item.get("evidence") or [] if isinstance(i, str)]
            if isinstance(item.get("evidence"), list)
            else []
        )
        reason = _objection(text, ids, facts)
        if reason:
            memo.struck.append(Struck(text, reason))
        else:
            memo.claims.append(Claim(text, tuple(dict.fromkeys(ids))))
    headline = " ".join(str(reply.get("headline") or "").split())
    if ADVICE.search(headline) or any(not matches(n, facts.values()) for n in find_numbers(headline)):
        memo.struck.append(
            Struck(headline, "headline states a number that is not on the fact sheet, or gives trading advice")
        )
        headline = ""
    memo.headline = headline
    memo.questions = [" ".join(q.split()) for q in reply.get("open_questions") or [] if isinstance(q, str)][:5]
    return memo


def _objection(text: str, ids: list[str], facts: dict[str, Fact]) -> str:
    if ADVICE.search(text):
        return "gives trading advice"
    if not ids:
        return "cites nothing"
    if unknown := [i for i in ids if i not in facts]:
        return f"cites facts that do not exist: {', '.join(unknown[:3])}"
    bad = [v.number.text for v in check_claim(text, [facts[i] for i in ids]) if v.status != "ok"]
    return f"{', '.join(bad[:3])} not found in the facts it cites" if bad else ""


# --- calling models -----------------------------------------------------------


def parse_model(spec: str) -> tuple[str, str]:
    """``provider``, ``provider:model`` or ``ollama:name:tag`` -> (provider, model)."""
    provider, _, model = spec.strip().partition(":")
    provider = provider.lower()
    if provider not in PROVIDERS:
        raise ModelCallError(
            f"Unknown provider {provider!r}. Use one of: {', '.join(PROVIDERS)}. Example: --model ollama:qwen3"
        )
    model = model or PROVIDERS[provider][2]
    if not model:
        raise ModelCallError(f"Name a model for {provider}, for example {provider}:your-model-name.")
    return provider, model


def check_ready(spec: str) -> tuple[str, str]:
    """Fail before any work is done when a key or address is missing."""
    provider, model = parse_model(spec)
    key = PROVIDERS[provider][1]
    if provider == "custom":
        _custom_url()
    elif key and not os.environ.get(key):
        raise ModelCallError(
            f"{key} is not set. Export it or put it in .env. To run without a key, use a local model: --model ollama:qwen3"
        )
    return provider, model


def _custom_url() -> str:
    base = os.environ.get("ATLAS_BASE_URL", "").rstrip("/")
    parts = urlsplit(base)
    if not base:
        raise ModelCallError(
            "Set ATLAS_BASE_URL to your OpenAI-compatible server, for example http://localhost:1234/v1."
        )
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")):
        raise ModelCallError("ATLAS_BASE_URL must use https unless it is on this computer.")
    return base + "/chat/completions"


def build_request(provider: str, model: str, system: str, user: str) -> tuple[str, dict, dict]:
    """The URL, headers and body for one call. Kept separate so tests can inspect it."""
    url, key_name, _ = PROVIDERS[provider]
    key = os.environ.get(key_name, "") if key_name else ""
    chat = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if provider == "anthropic":
        body = {
            "model": model,
            "max_tokens": MAX_OUTPUT,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"format": {"type": "json_schema", "schema": SCHEMA}},
        }
        return url, {"x-api-key": key, "anthropic-version": "2023-06-01"}, body
    if provider == "ollama":
        host = (os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
        host = host if "://" in host else f"http://{host}"
        # Ollama's default context is too short for the fact sheet and drops the start silently.
        return (
            f"{host}/api/chat",
            {},
            {"model": model, "messages": chat, "stream": False, "format": SCHEMA, "options": {"num_ctx": 16384}},
        )
    body = {"model": model, "messages": chat, "response_format": {"type": "json_object"}}
    body["max_completion_tokens" if provider == "openai" else "max_tokens"] = MAX_OUTPUT
    if provider == "custom":
        url = _custom_url()
    return url, {"Authorization": f"Bearer {key}"} if key else {}, body


def read_reply(provider: str, data: dict) -> tuple[str, int, int]:
    """Text and token counts from a provider's response, or an error that says what went wrong."""
    try:
        if provider == "anthropic":
            stop = data.get("stop_reason")
            if stop != "end_turn":
                raise ModelCallError(
                    {"max_tokens": "The reply was cut off.", "refusal": "The model declined to answer."}.get(
                        stop, f"The model stopped early ({stop})."
                    )
                )
            usage = data["usage"]
            spent = (
                usage["input_tokens"]
                + (usage.get("cache_creation_input_tokens") or 0)
                + (usage.get("cache_read_input_tokens") or 0)
            )
            return (
                "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text"),
                spent,
                usage["output_tokens"],
            )
        if provider == "ollama":
            if data.get("done_reason") == "length":
                raise ModelCallError("The reply was cut off.")
            return data["message"]["content"], data.get("prompt_eval_count") or 0, data.get("eval_count") or 0
        choice, usage = data["choices"][0], data.get("usage") or {}
        if choice.get("finish_reason") == "length":
            raise ModelCallError("The reply was cut off.")
        return choice["message"]["content"] or "", usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0
    except (KeyError, IndexError, TypeError, AttributeError):
        raise ModelCallError(f"{provider} returned an unexpected response.") from None


def call_model(provider: str, model: str, system: str, user: str) -> tuple[str, int, int]:
    url, headers, body = build_request(provider, model, system, user)
    local = urlsplit(url).hostname in ("localhost", "127.0.0.1", "::1")
    opener = build_opener(_NoRedirect(), *([ProxyHandler({})] if local else []))
    request = Request(
        url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers}, method="POST"
    )
    try:
        with opener.open(request, timeout=900 if local else 300) as response:
            data = json.loads(response.read(8_000_000))
    except HTTPError as error:
        raise ModelCallError(f"{provider} answered {error.code}: {_error_detail(error)}") from None
    except (URLError, TimeoutError, OSError) as error:
        hint = " Is Ollama running? Start it with `ollama serve`." if provider == "ollama" else ""
        raise ModelCallError(f"Could not reach {provider} ({getattr(error, 'reason', error)}).{hint}") from None
    except ValueError:
        raise ModelCallError(f"{provider} did not return JSON.") from None
    return read_reply(provider, data)


def _error_detail(error: HTTPError) -> str:
    """The provider's own message, with anything that looks like a key removed."""
    try:
        body = json.loads(error.read(4000))
        found = body.get("error", body) if isinstance(body, dict) else body
        text = found.get("message", "") if isinstance(found, dict) else str(found)
    except (ValueError, OSError):
        text = ""
    finally:
        error.close()
    return re.sub(r"\b(?:sk|key|AIza|gsk)[-_A-Za-z0-9*]{6,}", "[key]", text)[:300] or "no details"


Caller = Callable[[str, str, str, str], tuple[str, int, int]]


def run_panel(
    desk: Desk,
    spec: str,
    *,
    panel: tuple[str, ...] = CORE_PANEL,
    call: Caller = call_model,
    on_memo: Callable[[Memo], None] = lambda memo: None,
) -> Panel:
    """Ask each analyst in parallel, fact-check every claim, then let the CIO sum up."""
    provider, model = parse_model(spec)
    people = {p["id"]: p for p in roster()}
    if unknown := [i for i in panel if i not in people]:
        raise ModelCallError(f"No such agent: {', '.join(unknown)}. Run `atlas agents` for the list.")
    facts = {f.id: f for f in fact_sheet(desk)}
    sheet = sheet_text(desk, list(facts.values()))

    def ask(agent_id: str, extra_rules: str = "", extra_input: str = "") -> Memo:
        person = people[agent_id]
        memo = Memo(agent_id, person["role"])
        try:
            text, memo.tokens_in, memo.tokens_out = call(
                provider, model, RULES.format(**person) + extra_rules, sheet + extra_input
            )
            judge(memo_json(text), facts, memo)
        except ModelCallError as error:
            memo.error = {
                "MODEL_OUTPUT_NOT_JSON": "The reply was not valid JSON.",
                "EMPTY_MODEL_OUTPUT": "The reply was empty.",
                "REPLY_HAS_NO_CLAIMS": "The reply had no claims.",
            }.get(str(error), str(error))
        on_memo(memo)
        return memo

    analysts = [i for i in dict.fromkeys(panel) if i != CHAIR]
    with ThreadPoolExecutor(max_workers=1 if provider == "ollama" else 6) as pool:
        memos = list(pool.map(ask, analysts))
    if any(m.claims for m in memos):
        passed = "\n".join(f"{m.role}: {c.text} [{', '.join(c.evidence)}]" for m in memos for c in m.claims)
        memos.insert(0, ask(CHAIR, CHAIR_EXTRA, f"\n\nClaims that passed the fact check:\n{passed}"))
    return Panel(f"{provider}:{model}", memos)
