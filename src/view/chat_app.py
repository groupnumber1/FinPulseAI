"""FinPulseAI: the chat app (Phase 6 of docs/roadmap.md).

    uv run --env-file .env streamlit run src/view/chat_app.py

Ask about the companies in plain English. "Is Boeing healthy?" shows a
verdict card in the chat. Needs APP_ACCESS_CODE in .env (nobody gets in
without one) and stops making LLM calls past APP_DAILY_BUDGET_USD (default
$1/day); saved verdict cards are still shown then.
"""
import json
import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv()

from agents import chat, guard  # noqa: E402
from extract.companies import companies  # noqa: E402
from view.cards import esc, show_card  # noqa: E402

st.set_page_config(page_title="FinPulseAI", page_icon="📊", layout="centered")

EXAMPLES = ("Is Boeing financially healthy?",
            "Compare Apple's and Microsoft's profit margins",
            "What are Carvana's biggest risks?",
            "Any news about Intel this week?")


# --- access code -------------------------------------------------------------

def gate() -> bool:
    if st.session_state.get("let_in"):
        return True
    st.title("📊 FinPulseAI")
    if not guard.access_code_set():
        st.error("This app has no access code configured (APP_ACCESS_CODE), so it's closed.")
        return False
    tries = st.session_state.get("tries", 0)
    if tries >= guard.MAX_CODE_ATTEMPTS:
        st.error("Too many wrong codes. Reload the page to try again later.")
        return False
    with st.form("code"):
        code = st.text_input("Access code", type="password")
        if st.form_submit_button("Enter"):
            if guard.access_code_ok(code):
                st.session_state.let_in = True
                st.rerun()
            st.session_state.tries = tries + 1
            st.error("That code isn't right.")
    return False


# --- data the page shows (free: warehouse and saved verdicts, no LLM) ------

@st.cache_data(ttl=3600, show_spinner=False)
def price_history(ticker: str) -> list[dict]:
    try:
        from tools import warehouse
        return warehouse.get_price_history(ticker, 365)
    except Exception:
        return []


def saved_card(ticker: str) -> tuple[dict | None, str]:
    """(verdict, when it was made) without any LLM call: the valid saved
    verdict from Snowflake, else the newest local run record."""
    try:
        from agents import verdict_store
        if verdict_store.enabled():
            record = verdict_store.find(verdict_store.key_for(ticker))
            if record:
                return record["verdict"], record["started_at"]
    except Exception:
        pass
    from agents import runlog
    for path in runlog.saved_runs():
        if path.name.startswith(f"{ticker}_"):
            record = json.loads(path.read_text())
            if record.get("verdict") and not record.get("error"):
                return record["verdict"], record["started_at"]
    return None, ""


# --- the chat ----------------------------------------------------------------

def show_message(m: dict) -> None:
    with st.chat_message(m["role"]):
        st.markdown(esc(m["text"]))
        for v in m.get("verdicts", []):
            show_card(v, prices=price_history(v["ticker"]))
        if m.get("unverified"):
            st.warning("Some numbers in this answer couldn't be checked against the data: "
                       + "; ".join(esc(u) for u in m["unverified"]))
        if m.get("meta"):
            st.caption(m["meta"])


def answer(question: str, daily: guard.DailySpend) -> dict:
    session = st.session_state.setdefault("chat", chat.ChatSession())
    try:
        a = session.ask(question)
    except Exception as e:
        return {"role": "assistant", "text": "Sorry, something went wrong answering that. Please try again.",
                "meta": f"error: {type(e).__name__}"}
    daily.add(a.cost_usd)
    tools = ", ".join(dict.fromkeys(t["name"] for t in a.tool_calls)) or "none"
    return {"role": "assistant", "text": a.text, "unverified": a.unverified,
            "verdicts": [v.model_dump() for v in a.verdicts],
            "meta": f"Sources checked: {tools} · ${a.cost_usd:.4f}"}


def main() -> None:
    if not gate():
        return
    daily = guard.DailySpend()
    st.session_state.setdefault("messages", [])

    with st.sidebar:
        st.markdown("### 📊 FinPulseAI")
        st.caption("Plain-English financial health of US companies, from their SEC filings. "
                   "Every number is checked against the source. Not investment advice.")
        if st.button("New conversation"):
            st.session_state.messages = []
            st.session_state.pop("chat", None)
            st.rerun()
        st.markdown("**Companies covered**")
        st.caption(", ".join(f"{c.display_name} ({t})" for t, c in companies().items()))
        st.markdown("**Saved verdict cards** (free)")
        pick = st.selectbox("Company", list(companies()), label_visibility="collapsed",
                            format_func=lambda t: f"{companies()[t].display_name} ({t})")
        if st.button("Show saved card"):
            v, when = saved_card(pick)
            st.session_state.messages.append(
                {"role": "assistant", "text": f"Saved verdict for {companies()[pick].display_name}"
                 + (f", made {when[:10]}." if v else ": none saved yet. Ask about it in the chat."),
                 "verdicts": [v] if v else []})
        st.caption(f"Today's AI budget left: \\${daily.remaining():.2f} of \\${daily.budget_usd:.2f}")

    st.title("📊 FinPulseAI")
    if not st.session_state.messages:
        st.markdown("Ask about a company's financial health in plain English. For example:")
        for q in EXAMPLES:
            if st.button(q):
                st.session_state.pending = q
                st.rerun()

    for m in st.session_state.messages:
        show_message(m)

    can_ask = daily.can_ask()
    if not can_ask:
        st.info("Today's AI budget is used up, so new questions are paused until tomorrow (UTC). "
                "Saved verdict cards in the sidebar still work.")
    question = st.chat_input("Ask about a company…", disabled=not can_ask) or st.session_state.pop("pending", None)
    if question and can_ask:
        st.session_state.messages.append({"role": "user", "text": question})
        show_message(st.session_state.messages[-1])
        with st.spinner("Checking the filings…"):
            reply = answer(question, daily)
        st.session_state.messages.append(reply)
        show_message(reply)


main()
