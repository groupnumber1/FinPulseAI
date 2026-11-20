"""FinPulseAI: the chat app (Phase 6 of docs/roadmap.md).

    uv run --env-file .env streamlit run src/view/chat_app.py

Ask about the companies in plain English. "Is Boeing healthy?" shows a
verdict card in the chat. Needs APP_ACCESS_CODE in .env (nobody gets in
without one) and stops making LLM calls past APP_DAILY_BUDGET_USD (default
$1/day); saved verdict cards are still shown then. The look is set in
.streamlit/config.toml.
"""
import json
import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv()

from agents import chat, guard, users, voice  # noqa: E402
from extract.companies import companies  # noqa: E402
from view.cards import card_title, esc, show_card  # noqa: E402

st.set_page_config(page_title="FinPulseAI", page_icon=":material/monitoring:", layout="centered",
                   menu_items={"About": "FinPulseAI: the financial health of US companies, from their "
                                        "SEC filings. Educational information, not investment advice."})

EXAMPLES = ("Is Boeing financially healthy?",
            "Compare Apple's and Microsoft's profit margins",
            "What are Carvana's biggest risks?",
            "Any news about Intel this week?")
MAX_OPEN_CARDS = 2           # more cards than this in one answer are shown collapsed
RISK_ORDER = {"at_risk": 0, "watch": 1, "healthy": 2}   # riskiest first in a long list
MAX_VOICE_PER_SESSION = 20   # recordings per visit, to protect the Gradium credits
AVATAR = {"user": ":material/person:", "assistant": ":material/query_stats:"}
# What each tool read, in words a visitor knows (the tool names are internal).
SOURCE_OF = {"get_company_snapshot": "SEC filings", "get_financial_history": "SEC filings",
             "get_price_history": "share prices", "search_risk_factors": "10-K risk factors",
             "get_recent_news": "news", "analyze_company": "FinPulseAI verdict (filings, prices, news)",
             "list_companies": "company list"}


def header(subtitle: str) -> None:
    st.markdown("## FinPulseAI")
    st.caption(subtitle)


# --- access code -------------------------------------------------------------

def gate() -> bool:
    """Signed in? With accounts (data/users.json): username and password, and a
    signed 12-hour pass in the address bar so a reload or an app restart keeps
    you signed in. With no accounts yet: the shared access code (APP_ACCESS_CODE)."""
    ss = st.session_state
    if ss.get("user"):
        return True
    accounts = users.any_users()
    if accounts and (name := users.read_pass(st.query_params.get("s"))):
        ss.user = name
        return True
    header("The financial health of US companies, from their SEC filings.")
    if not accounts and not guard.access_code_set():
        st.error("Sign-in isn't set up on this server (no accounts and no APP_ACCESS_CODE), so the app is closed.")
        return False
    tries = ss.get("tries", 0)
    if tries >= guard.MAX_CODE_ATTEMPTS:
        st.error("Too many wrong tries. Reload the page to try again later.")
        return False
    with st.form("sign-in", border=True):
        st.markdown("**Sign in**")
        if accounts:
            username = st.text_input("Username", autocomplete="username")
            password = st.text_input("Password", type="password", autocomplete="current-password")
        else:
            code = st.text_input("Access code", type="password", placeholder="The code you were given")
        if st.form_submit_button("Sign in", type="primary", width="stretch"):
            name = users.check(username, password) if accounts else ("guest" if guard.access_code_ok(code) else None)
            if name:
                ss.user = name
                if accounts and (token := users.make_pass(name)):
                    st.query_params["s"] = token
                st.rerun()
            ss.tries = tries + 1
            st.error("That username or password isn't right." if accounts
                     else "That code isn't right. Check it and try again.")
    st.caption("Invite only. Educational information, not investment advice.")
    return False


def sign_out() -> None:
    for key in ("user", "messages", "chat", "tries", "manage_users", "added"):
        st.session_state.pop(key, None)
    st.query_params.clear()
    st.rerun()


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
    with st.chat_message(m["role"], avatar=AVATAR[m["role"]]):
        st.markdown(esc(m["text"]))
        verdicts = m.get("verdicts", [])
        if len(verdicts) <= MAX_OPEN_CARDS:
            for v in verdicts:
                show_card(v, prices=price_history(v["ticker"]))
        else:   # e.g. "which companies are risky?": one line each, opened on click
            st.caption(f"{len(verdicts)} verdict cards. Open one to see its figures and sources.")
            for v in sorted(verdicts, key=lambda v: RISK_ORDER[v["rating"]]):
                with st.expander(card_title(v)):
                    show_card(v, prices=price_history(v["ticker"]))
        if m.get("unverified"):
            st.warning("Some figures in this answer couldn't be matched to the data, so treat them "
                       "with care: " + "; ".join(esc(u) for u in m["unverified"]), icon=":material/error:")
        if m.get("sources"):            # none for a refusal or a general answer
            st.caption(f"Checked against: {m['sources']}",
                       help=f"Cost of this answer: ${m.get('cost_usd', 0):.4f}")


def answer(question: str, daily: guard.DailySpend) -> dict:
    session = st.session_state.setdefault("chat", chat.ChatSession())
    try:
        a = session.ask(question)
    except Exception:
        return {"role": "assistant", "text": "Sorry, something went wrong answering that. Please try again."}
    daily.add(a.cost_usd)
    sources = " · ".join(dict.fromkeys(SOURCE_OF.get(t["name"], t["name"]) for t in a.tool_calls))
    return {"role": "assistant", "text": a.text, "unverified": a.unverified,
            "verdicts": [v.model_dump() for v in a.verdicts],
            "sources": sources, "cost_usd": a.cost_usd}


def read_input(value) -> tuple[str | None, str | None, str | None]:
    """The chat box's value -> (question, text for the box, message). See voice.from_chat."""
    if value is None:
        return None, None, None
    if isinstance(value, str):
        return voice.from_chat(value, None)
    audio = getattr(value, "audio", None)
    if audio is not None:
        ss = st.session_state
        if ss.get("voice_used", 0) >= MAX_VOICE_PER_SESSION:
            return None, value.text or None, "Voice limit for this visit reached. Please type your question."
        ss.voice_used = ss.get("voice_used", 0) + 1
        with st.spinner("Listening…"):
            return voice.from_chat(value.text, audio.getvalue())
    return voice.from_chat(value.text, None)


def _close_manage_users() -> None:
    st.session_state.manage_users = False


@st.dialog("Manage users", width="medium", icon=":material/group:", on_dismiss=_close_manage_users)
def manage_users() -> None:
    """Admins only (APP_ADMINS): add an account, see who has one, remove one."""
    ss = st.session_state
    me = ss.get("user")
    if not users.is_admin(me):
        st.error("Only admins can manage users.")
        return
    st.markdown("**Add a user**")
    with st.form("add-user", clear_on_submit=True, border=False):
        name = st.text_input("Username", placeholder="Lowercase, e.g. jsmith", autocomplete="off")
        typed = st.text_input("Password", type="password", autocomplete="new-password",
                              placeholder=f"At least {users.MIN_PASSWORD} characters, or leave empty to generate one")
        if st.form_submit_button("Add user", type="primary", icon=":material/person_add:"):
            password = typed or users.new_password()
            try:
                users.add(name, password)
                ss.added = (name.strip().lower(), None if typed else password)
            except ValueError as e:
                ss.added = None
                st.error(str(e))
    if ss.get("added"):
        added, generated = ss.added
        st.success(f"Added {added}.", icon=":material/check:")
        if generated:
            st.caption("Their password. It's shown only once: copy it and send it to them privately.")
            st.code(generated, language=None)

    st.markdown("**Users**")
    for name, created in users.list_users():
        left, right = st.columns([4, 1], vertical_alignment="center")
        role = " · admin" if users.is_admin(name) else ""
        left.markdown(f"{esc(name)}{role}  \n:gray[added {created}]")
        if name != me and right.button("Remove", key=f"remove-{name}", type="tertiary"):
            users.remove(name)
            ss.added = None
            st.rerun()


def sidebar(daily: guard.DailySpend) -> None:
    with st.sidebar:
        st.markdown("### FinPulseAI")
        st.caption("Plain-English financial health of US companies, from their SEC filings. "
                   "Every figure is checked against its source.")
        if st.session_state.get("user") not in (None, "guest"):
            st.caption(f"Signed in as **{esc(st.session_state.user)}**")
        if st.button("New conversation", icon=":material/add_comment:", width="stretch"):
            st.session_state.messages = []
            st.session_state.pop("chat", None)
            st.rerun()

        st.markdown("**Saved verdict cards**")
        pick = st.selectbox("Company", list(companies()), label_visibility="collapsed",
                            format_func=lambda t: f"{companies()[t].display_name} ({t})")
        if st.button("Show card", icon=":material/article:", width="stretch",
                     help="Shows the latest saved card. Free: no AI call."):
            v, when = saved_card(pick)
            st.session_state.messages.append(
                {"role": "assistant", "text": f"Saved verdict for {companies()[pick].display_name}"
                 + (f", made {when[:10]}." if v else ": none saved yet. Ask about it in the chat."),
                 "verdicts": [v] if v else []})

        with st.expander("Companies covered", icon=":material/domain:"):
            for t, c in companies().items():
                st.markdown(f"- {c.display_name} · `{t}`")

        st.divider()
        used = min(daily.spent() / daily.budget_usd, 1.0) if daily.budget_usd else 1.0
        st.progress(used, text=f"Today's AI usage: \\${daily.spent():.3f} of \\${daily.budget_usd:.2f}")
        if users.is_admin(st.session_state.get("user")):
            if st.button("Manage users", icon=":material/group:", width="stretch"):
                st.session_state.added, st.session_state.manage_users = None, True
            if st.session_state.get("manage_users"):      # stays open until closed
                manage_users()
        if st.button("Sign out", icon=":material/logout:", width="stretch", type="tertiary"):
            sign_out()
        st.caption("Data: SEC EDGAR, Yahoo Finance, news via Tavily. "
                   "Educational information, not investment advice.")


def main() -> None:
    if not gate():
        return
    daily = guard.DailySpend()
    st.session_state.setdefault("messages", [])
    sidebar(daily)

    can_ask = daily.can_ask()
    ss = st.session_state
    if ss.get("prefill") is not None:                 # a transcript goes back into the box
        ss["ask"] = ss.pop("prefill")
    # Read the question first (the input box stays pinned at the bottom wherever
    # it is called), so the example buttons are gone as soon as one is asked.
    voice_on = voice.enabled() and can_ask
    value = st.chat_input("Ask about a company, or tap the mic to speak" if voice_on
                          else "Ask about a company, e.g. “Is Costco healthy?”",
                          key="ask", disabled=not can_ask, max_chars=500,
                          accept_audio=voice_on, audio_sample_rate=24000)
    question, prefill, note = read_input(value)
    if prefill is not None or note:
        ss.prefill, ss.voice_note = prefill, note or "Check the text in the box, then press Enter to ask."
        st.rerun()
    if ss.get("voice_note"):
        st.toast(ss.pop("voice_note"), icon=":material/mic:")
    question = question or ss.pop("pending", None)
    if question and can_ask:
        ss.messages.append({"role": "user", "text": question})

    header("Ask about the financial health of 12 US companies. Answers come from their SEC filings, "
           "share prices and news, and every figure is checked.")
    if not st.session_state.messages:
        st.markdown("**Try asking**")
        cols = st.columns(2)
        for i, q in enumerate(EXAMPLES):
            if cols[i % 2].button(q, width="stretch", key=f"example-{i}"):
                st.session_state.pending = q
                st.rerun()

    for m in st.session_state.messages:
        show_message(m)

    if not can_ask:
        st.info("Today's AI budget is used up, so new questions are paused until tomorrow (UTC). "
                "Saved verdict cards in the sidebar still work.", icon=":material/schedule:")
    if question and can_ask:
        with st.spinner("Reading the filings…"):
            reply = answer(question, daily)
        st.session_state.messages.append(reply)
        show_message(reply)

main()
