"""The chat agent (step 2 of the plan in docs/roadmap.md): one Claude agent with
the warehouse tools answers free questions about the companies, with
citations. "Is X healthy?" goes to `analyze_company`, which returns the saved
verdict card or makes a new one, and the app shows the card with the answer.

Every answer is checked in code before it's returned (`check_answer`): each
number must match something a tool returned in this conversation (at the
precision written), and each link must be one a tool returned. If not, the
agent is told what failed and gets one rewrite; numbers still unmatched after
that are listed in `Answer.unverified`, so the app can flag them.

This check is looser than the verdict card's Verifier: it knows a number came
from the tools, not which field it came from. Small whole numbers without a
unit ("3 of 5", "12 companies") are not checked.

    uv run --env-file .env python src/agents/chat_cli.py
"""
import json
import logging
import re
import time
from dataclasses import dataclass, field

from agents import prompts
from agents.llm import MODEL, BudgetExceeded, Spend, cost_usd
from agents.schemas import Verdict
from agents.verifier import Parsed, _close, _NUMBER, _without_dates, numbers_in

log = logging.getLogger(__name__)

MAX_TOKENS = 4000              # chat answers are short (~200 words)
EFFORT = "low"
QUESTION_BUDGET_USD = 0.05     # LLM calls for one question (a verdict run has its own cap)
MAX_TOOL_ROUNDS = 8            # model turns per question, tools included
MAX_HISTORY_TURNS = 6          # earlier question/answer pairs sent with a new question
SMALL_INT = 12                 # unitless whole numbers up to this aren't checked
_URL = re.compile(r"https?://[^\s)\]>\"']+")

TOOL_SPECS = [
    {"name": "list_companies",
     "description": "The companies FinPulseAI covers: ticker, name, sector.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_company_snapshot",
     "description": "One company's latest quarter with data (figures, ratios, growth), its latest "
                    "share price and 1-year return, and the filing (filing_url) to cite.",
     "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}},
                      "required": ["ticker"]}},
    {"name": "get_financial_history",
     "description": "The most recent `quarters` fiscal quarters (newest first), one row per filing: "
                    "figures, ratios, growth, and each filing's filing_url.",
     "input_schema": {"type": "object", "properties": {
         "ticker": {"type": "string"},
         "quarters": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8}},
         "required": ["ticker"]}},
    {"name": "get_price_history",
     "description": "Daily share prices for the last `days` calendar days, oldest first. Prices "
                    "come from Yahoo Finance; cite them as such.",
     "input_schema": {"type": "object", "properties": {
         "ticker": {"type": "string"},
         "days": {"type": "integer", "minimum": 1, "maximum": 365, "default": 90}},
         "required": ["ticker"]}},
    {"name": "search_risk_factors",
     "description": "The passages of a company's 10-K risk factors (Item 1A) most relevant to "
                    "`query`, best first, each with its filing_url. Searches the latest 10-K "
                    "unless `fiscal_year` is given. Empty when no risk text was extracted.",
     "input_schema": {"type": "object", "properties": {
         "ticker": {"type": "string"},
         "query": {"type": "string", "description": "What to look for, e.g. 'debt and liquidity risks'."},
         "k": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
         "fiscal_year": {"type": "integer"}},
         "required": ["ticker", "query"]}},
    {"name": "get_recent_news",
     "description": "News stories about a company from the last `days` days, newest first, from "
                    "established outlets. Reported, not verified: use for context, and take "
                    "financial figures from the filings.",
     "input_schema": {"type": "object", "properties": {
         "ticker": {"type": "string"},
         "days": {"type": "integer", "minimum": 1, "maximum": 30, "default": 7},
         "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10}},
         "required": ["ticker"]}},
    {"name": "analyze_company",
     "description": "FinPulseAI's verified financial-health verdict for one company: a rating "
                    "(healthy, watch or at_risk), how confident it is, and the reasons, with "
                    "sources. The app shows it as a card. Use it for 'is X healthy?' or 'analyze X'.",
     "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}},
                      "required": ["ticker"]}},
]


@dataclass
class Answer:
    text: str
    verdicts: list[Verdict] = field(default_factory=list)   # cards to show with the answer
    unverified: list[str] = field(default_factory=list)     # numbers or links that failed the check
    tool_calls: list[dict] = field(default_factory=list)    # name, input, seconds, error
    calls: list[dict] = field(default_factory=list)         # one record per LLM call
    verdict_cost_usd: float = 0.0
    rewritten: bool = False

    @property
    def cost_usd(self) -> float:
        return sum(c["cost_usd"] for c in self.calls) + self.verdict_cost_usd


def system_prompt() -> str:
    from extract.companies import companies

    covered = "\n".join(f"- {c.ticker}: {c.display_name} ({c.sector})" for c in companies().values())
    return f"{prompts.load('chat')[0]}\n\nCompanies FinPulseAI covers:\n{covered}"


# --- the answer check -------------------------------------------------------

class Evidence:
    """What the tools returned in one conversation: every number, and every
    link. Strings are read for numbers too (news snippets, risk passages, the
    verdict's own sentences)."""

    def __init__(self):
        self.values: list[float] = []
        self.texts: list[Parsed] = []
        self.urls: set[str] = set()
        self.forms: dict[str, str] = {}      # filing URL -> "10-K" / "10-Q", when a tool said which

    def add(self, result) -> None:
        if isinstance(result, bool) or result is None:
            return
        if isinstance(result, (int, float)):
            self.values.append(abs(float(result)))
        elif isinstance(result, str):
            self.urls.update(u.rstrip(".,;") for u in _URL.findall(result))
            self.texts += numbers_in(_URL.sub(" ", result))
        elif isinstance(result, dict):
            url = result.get("filing_url")
            if isinstance(url, str):
                if result.get("form") in ("10-K", "10-Q"):
                    self.forms[url] = result["form"]
                elif "passage_text" in result:       # risk factors come only from 10-Ks
                    self.forms[url] = "10-K"
            for v in result.values():
                self.add(v)
        elif isinstance(result, (list, tuple)):
            for v in result:
                self.add(v)

    def has(self, n: Parsed) -> bool:
        for v in self.values:
            # A fraction from the tools (0.0048) may be written as a percent (0.48%).
            if _close(n.magnitude, n.half_unit, v) or (n.percent and _close(n.magnitude, n.half_unit, v * 100)):
                return True
        return any(n.percent == t.percent and _close(n.magnitude, max(n.half_unit, t.half_unit), t.magnitude)
                   for t in self.texts)


_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_FORM = re.compile(r"\b10-[KQ]\b")


def check_answer(text: str, evidence: Evidence) -> list[str]:
    """Numbers and links in `text` that the tools didn't return, and links
    labelled with the wrong form (a 10-K called a 10-Q)."""
    problems = [f"the link {u} was not returned by a tool"
                for u in (u.rstrip(".,;") for u in _URL.findall(text)) if u not in evidence.urls]
    for label, url in _LINK.findall(text):
        actual = evidence.forms.get(url.rstrip(".,;"))
        named = _FORM.findall(label)
        if actual and named and any(f != actual for f in named):
            problems.append(f"the link labelled {label!r} points to a {actual}, not a {named[0]}: label it {actual}")
    prose = _without_dates(_URL.sub(" ", text))
    for m in _NUMBER.finditer(prose):
        n = Parsed(m)
        if n.year_like or (not n.currency and not n.percent and n.scale == 1 and n.decimals == 0
                           and n.magnitude <= SMALL_INT):
            continue
        if not evidence.has(n):
            problems.append(f"the number {m.group(0).strip()!r} does not match anything the tools returned")
    return problems


# --- the agent --------------------------------------------------------------

def _verdict_for_model(v: Verdict, cached: bool) -> dict:
    j = v.verdict
    sources = {i.id: i.source for i in v.evidence.items}
    filings = {}
    for i in v.evidence.items:
        m = _FORM.search(i.label)
        if i.kind == "financials" and m:
            filings[i.source] = m.group(0)
    return {
        "ticker": v.ticker, "company": v.company, "rating": v.rating, "confidence": v.confidence,
        "votes": v.votes, "saved_verdict": cached,
        "headline": j.headline, "summary": j.summary,
        "key_points": [{"text": p.text, "sources": [sources[e] for e in p.evidence_ids if e in sources]}
                       for p in j.key_points],
        "bull_points": [p.text for p in j.bull_points],
        "bear_points": [p.text for p in j.bear_points],
        "caveats": j.caveats,
        "filings": [{"form": f, "filing_url": u} for u, f in filings.items()],
    }


def _as_param(block) -> dict:
    """A response content block as it's sent back in the next request."""
    if block.type == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    if block.type == "text":
        return {"type": "text", "text": block.text}
    return block.model_dump(exclude_none=True)


class ChatSession:
    """One conversation. `client` is an anthropic.Anthropic (created on first
    use); `analyze` is verdict_store.get_or_run, replaceable in tests."""

    def __init__(self, client=None, tools=None, analyze=None, question_budget_usd: float = QUESTION_BUDGET_USD):
        self._client = client
        self._tools = tools
        self._analyze = analyze
        self.budget = question_budget_usd
        self.history: list[dict] = []        # finished turns, text only
        self.evidence = Evidence()           # kept for the whole conversation
        self._system = None

    # dependencies, imported only when used
    def client(self):
        if self._client is None:
            from agents.llm import anthropic_client
            self._client = anthropic_client()
        return self._client

    def tools(self) -> dict:
        if self._tools is None:
            from tools import warehouse
            self._tools = dict(warehouse.TOOLS)
        return self._tools

    def analyze(self, ticker: str):
        if self._analyze is None:
            from agents import verdict_store
            self._analyze = verdict_store.get_or_run
        return self._analyze(ticker)

    def _run_tool(self, name: str, args: dict, answer: Answer) -> tuple[str, bool]:
        """(tool result as JSON text, is_error)."""
        from tools.warehouse import ToolInputError

        started = time.monotonic()
        record = {"name": name, "input": args}
        try:
            if name == "analyze_company":
                verdict, cost, cached = self.analyze(args.get("ticker", ""))
                answer.verdict_cost_usd += cost
                answer.verdicts.append(verdict)
                result = _verdict_for_model(verdict, cached)
            elif name in self.tools():
                result = self.tools()[name](**args)
            else:
                raise ToolInputError(f"unknown tool {name!r}")
            self.evidence.add(result)
            return json.dumps(result, default=str), False
        except (ToolInputError, TypeError) as e:     # the model's mistake: tell it, so it can fix the call
            record["error"] = str(e)
            return f"Error: {e}", True
        except Exception as e:                       # ours: log it, give the model nothing internal
            log.exception("tool %s failed", name)
            record["error"] = f"{type(e).__name__}"
            return "Error: this tool failed. Tell the user the data isn't available right now.", True
        finally:
            record["seconds"] = round(time.monotonic() - started, 2)
            answer.tool_calls.append(record)

    def _create(self, messages: list[dict], spend: Spend, answer: Answer):
        if self._system is None:
            self._system = system_prompt()
        spend.reserve()
        started = time.monotonic()
        try:
            resp = self.client().messages.create(
                model=MODEL, max_tokens=MAX_TOKENS,
                # Tools and system prompt are the same on every call: cache them.
                system=[{"type": "text", "text": self._system, "cache_control": {"type": "ephemeral"}}],
                tools=TOOL_SPECS, messages=messages,
                output_config={"effort": EFFORT},
            )
        except Exception:
            spend.settle(None)
            raise
        usage = resp.usage.model_dump()
        record = {"role": "chat", "model": MODEL, "stop_reason": resp.stop_reason,
                  "latency_s": round(time.monotonic() - started, 2), "usage": usage,
                  "cost_usd": cost_usd(usage)}
        spend.settle(record)
        answer.calls.append(record)
        return resp

    def _loop(self, messages: list[dict], spend: Spend, answer: Answer) -> str:
        """Run model turns, answering tool calls, until the model gives a
        final text answer. Appends to `messages`."""
        for _ in range(MAX_TOOL_ROUNDS):
            resp = self._create(messages, spend, answer)
            messages.append({"role": "assistant", "content": [_as_param(b) for b in resp.content]})
            if resp.stop_reason != "tool_use":
                text = "".join(b.text for b in resp.content if b.type == "text").strip()
                if resp.stop_reason == "end_turn" and text:
                    return text
                return text or "Sorry, I couldn't finish that answer. Please try again or rephrase."
            results = []
            for block in resp.content:
                if block.type == "tool_use":
                    content, is_error = self._run_tool(block.name, block.input, answer)
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": content, "is_error": is_error})
            messages.append({"role": "user", "content": results})
        return "Sorry, that question needed too many steps. Try asking about one thing at a time."

    def ask(self, question: str) -> Answer:
        answer = Answer(text="")
        spend = Spend(cap_usd=self.budget)
        messages = [m for turn in self.history[-MAX_HISTORY_TURNS:] for m in turn]
        messages.append({"role": "user", "content": question})
        try:
            text = self._loop(messages, spend, answer)
            problems = check_answer(text, self.evidence)
            if problems:
                answer.rewritten = True
                messages.append({"role": "user", "content": (
                    "Before this answer is shown, an automatic check found problems:\n"
                    + "\n".join(f"- {p}" for p in problems)
                    + "\nRewrite your whole answer for the user. Use only numbers and links exactly as the "
                      "tools returned them (rounding is fine), or call a tool to get them. Don't compute new "
                      "numbers: state both figures instead. Don't mention this check.")})
                text = self._loop(messages, spend, answer)
                problems = check_answer(text, self.evidence)
            answer.unverified = problems
        except BudgetExceeded:
            text = "Sorry, that question took more work than I'm allowed to spend on one answer. Try a narrower question."
        answer.text = text
        self.history.append([{"role": "user", "content": question}, {"role": "assistant", "content": text}])
        return answer
