"""FinPulseAI: the chat app, a frontend to the FastAPI backend (src/api/main.py).

    uv run --env-file .env uvicorn api.main:app --app-dir src --port 8000    # the API first
    uv run streamlit run src/view/chat_app.py                                 # then the app

Ask about the companies in plain English, typed or spoken. "Is Boeing
healthy?" shows a verdict card in the chat. Every action goes through the API
with the signed-in user's token (src/view/api_client.py): sign-in, answers,
saved cards, prices, voice and Manage users. The app itself holds no database
or AI keys. The look is set in .streamlit/config.toml.
"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents import voice  # noqa: E402  (pure text handling; transcription runs in the API)
from view import api_client as api  # noqa: E402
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
MIN_PASSWORD = 10            # as in agents/users.py; the API enforces it
AVATAR = {"user": ":material/person:", "assistant": ":material/query_stats:"}
# What each tool read, in words a visitor knows (the tool names are internal).
SOURCE_OF = {"get_company_snapshot": "SEC filings", "get_financial_history": "SEC filings",
             "get_price_history": "share prices", "search_risk_factors": "10-K risk factors",
             "get_recent_news": "news", "analyze_company": "FinPulseAI verdict (filings, prices, news)",
             "list_companies": "company list"}


def header(subtitle: str) -> None:
    st.markdown("## FinPulseAI")
    st.caption(subtitle)


# --- sign-in -------------------------------------------------------------------

def gate() -> bool:
    """Signed in? The token lives in the session and, as a 12-hour pass, in
    the address bar, so a reload or a restart keeps you signed in. Each run
    asks the API who the token belongs to (and whether questions are allowed)."""
    ss = st.session_state
    token = ss.get("token") or st.query_params.get("s")
    if token:
        try:
            ss.me, ss.token = api.me(token), token
            return True
        except api.ApiError as e:
            if e.status != 401:                       # the service is down, not the token
                header("The financial health of US companies, from their SEC filings.")
                st.error(str(e))
                return False
            ss.pop("token", None)
            st.query_params.clear()
    header("The financial health of US companies, from their SEC filings.")
    with st.form("sign-in", border=True):
        st.markdown("**Sign in**")
        username = st.text_input("Username", autocomplete="username")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        if st.form_submit_button("Sign in", type="primary", width="stretch"):
            try:
                ss.token = api.sign_in(username, password)
                st.query_params["s"] = ss.token
                st.rerun()
            except api.ApiError as e:
                st.error(str(e))
    st.caption("Invite only. Educational information, not investment advice.")
    return False


def sign_out() -> None:
    for key in ("token", "me", "messages", "conversation_id", "manage_users", "added"):
        st.session_state.pop(key, None)
    st.query_params.clear()
    st.rerun()


# --- data from the API (free: no AI call) -----------------------------------

@st.cache_data(ttl=3600, show_spinner=False)
def companies(_token: str) -> dict[str, dict]:
    return {c["ticker"]: c for c in api.companies(_token)}


@st.cache_data(ttl=3600, show_spinner=False)
def price_history(ticker: str, _token: str) -> list[dict]:
    try:
        return api.prices(_token, ticker)
    except api.ApiError:
        return []


# --- the chat ----------------------------------------------------------------

def show_message(m: dict) -> None:
    token, histories = st.session_state.token, m.get("histories", {})
    with st.chat_message(m["role"], avatar=AVATAR[m["role"]]):
        st.markdown(esc(m["text"]))
        verdicts = m.get("verdicts", [])

        def card(v):
            show_card(v, prices=price_history(v["ticker"], token), history=histories.get(v["ticker"]))
        if len(verdicts) <= MAX_OPEN_CARDS:
            for v in verdicts:
                card(v)
        else:   # e.g. "which companies are risky?": one line each, opened on click
            st.caption(f"{len(verdicts)} verdict cards. Open one to see its figures and sources.")
            for v in sorted(verdicts, key=lambda v: RISK_ORDER[v["rating"]]):
                with st.expander(card_title(v)):
                    card(v)
        if m.get("unverified"):
            st.warning("Some figures in this answer couldn't be matched to the data, so treat them "
                       "with care: " + "; ".join(esc(u) for u in m["unverified"]), icon=":material/error:")
        if m.get("sources"):            # none for a refusal or a general answer
            st.caption(f"Checked against: {m['sources']}",
                       help=f"Cost of this answer: ${m.get('cost_usd', 0):.4f}")


def answer(question: str) -> dict:
    ss = st.session_state
    try:
        r = api.ask(ss.token, question, ss.get("conversation_id"))
    except api.ApiError as e:
        text = str(e) if e.status in (0, 429) else "Sorry, something went wrong answering that. Please try again."
        return {"role": "assistant", "text": text}
    ss.conversation_id = r["conversation_id"]
    sources = " · ".join(dict.fromkeys(SOURCE_OF.get(t, t) for t in r["tools_used"]))
    return {"role": "assistant", "text": r["answer"], "unverified": r["unverified"], "verdicts": r["verdicts"],
            "histories": r.get("rating_history", {}), "sources": sources, "cost_usd": r["cost_usd"]}


def read_input(value) -> tuple[str | None, str | None, str | None]:
    """The chat box's value -> (question, text for the box, message). A
    recording is transcribed by the API and put back in the box; see
    voice.from_chat."""
    if value is None:
        return None, None, None
    if isinstance(value, str):
        return voice.from_chat(value, None)
    audio = getattr(value, "audio", None)
    if audio is None:
        return voice.from_chat(value.text, None)

    def transcribe(wav: bytes) -> str:
        try:
            return api.transcribe(st.session_state.token, wav)
        except api.ApiError as e:
            raise voice.VoiceError(str(e)) from None
    with st.spinner("Listening…"):
        return voice.from_chat(value.text, audio.getvalue(), transcribe=transcribe)


def _close_manage_users() -> None:
    st.session_state.manage_users = False


@st.dialog("Manage users", width="medium", icon=":material/group:", on_dismiss=_close_manage_users)
def manage_users() -> None:
    """Admins only: add an account, see who has one, remove one (all via the API)."""
    ss = st.session_state
    st.markdown("**Add a user**")
    with st.form("add-user", clear_on_submit=True, border=False):
        name = st.text_input("Username", placeholder="Lowercase, e.g. jsmith", autocomplete="off")
        typed = st.text_input("Password", type="password", autocomplete="new-password",
                              placeholder=f"At least {MIN_PASSWORD} characters, or leave empty to generate one")
        if st.form_submit_button("Add user", type="primary", icon=":material/person_add:"):
            try:
                r = api.add_user(ss.token, name, typed)
                ss.added = (r["username"], r["password"])
            except api.ApiError as e:
                ss.added = None
                st.error(str(e))
    if ss.get("added"):
        added, generated = ss.added
        st.success(f"Added {added}.", icon=":material/check:")
        if generated:
            st.caption("Their password. It's shown only once: copy it and send it to them privately.")
            st.code(generated, language=None)

    st.markdown("**Users**")
    try:
        people = api.list_users(ss.token)
    except api.ApiError as e:
        st.error(str(e))
        return
    for p in people:
        left, right = st.columns([4, 1], vertical_alignment="center")
        role = " · admin" if p["admin"] else ""
        left.markdown(f"{esc(p['username'])}{role}  \n:gray[added {p['added']}]")
        if p["username"] != ss.me["username"] and right.button("Remove", key=f"remove-{p['username']}",
                                                                type="tertiary"):
            try:
                api.remove_user(ss.token, p["username"])
            except api.ApiError as e:
                st.error(str(e))
            ss.added = None
            st.rerun()


def show_saved_card(ticker: str, name: str) -> None:
    ss = st.session_state
    try:
        r = api.saved_verdict(ss.token, ticker)
        ss.messages.append({"role": "assistant", "text": f"Saved verdict for {name}, made {r['made_at'][:10]}.",
                            "verdicts": [r["verdict"]], "histories": {ticker: r["rating_history"]}})
    except api.ApiError as e:
        ss.messages.append({"role": "assistant", "text": f"Saved verdict for {name}: {e}"})


def sidebar() -> None:
    ss = st.session_state
    known = companies(ss.token)
    with st.sidebar:
        st.markdown("### FinPulseAI")
        st.caption("Plain-English financial health of US companies, from their SEC filings. "
                   "Every figure is checked against its source.")
        st.caption(f"Signed in as **{esc(ss.me['username'])}**")
        if st.button("New conversation", icon=":material/add_comment:", width="stretch"):
            ss.messages = []
            ss.pop("conversation_id", None)
            st.rerun()

        st.markdown("**Saved verdict cards**")
        pick = st.selectbox("Company", list(known), label_visibility="collapsed",
                            format_func=lambda t: f"{known[t]['name']} ({t})")
        if st.button("Show card", icon=":material/article:", width="stretch",
                     help="Shows the latest saved card. Free: no AI call."):
            show_saved_card(pick, known[pick]["name"])

        with st.expander("Companies covered", icon=":material/domain:"):
            for t, c in known.items():
                st.markdown(f"- {c['name']} · `{t}`")

        st.divider()
        if ss.me["admin"]:
            if st.button("Manage users", icon=":material/group:", width="stretch"):
                ss.added, ss.manage_users = None, True
            if ss.get("manage_users"):      # stays open until closed
                manage_users()
        if st.button("Sign out", icon=":material/logout:", width="stretch", type="tertiary"):
            sign_out()
        st.caption("Data: SEC EDGAR, Yahoo Finance, news via Tavily. "
                   "Educational information, not investment advice.")


def main() -> None:
    if not gate():
        return
    ss = st.session_state
    ss.setdefault("messages", [])
    sidebar()

    can_ask = ss.me["can_ask"]          # the API's daily spend cap
    if ss.get("prefill") is not None:   # a transcript goes back into the box
        ss["ask"] = ss.pop("prefill")
    # Read the question first (the input box stays pinned at the bottom wherever
    # it is called), so the example buttons are gone as soon as one is asked.
    voice_on = ss.me["voice"] and can_ask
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

    header(f"Ask about the financial health of {len(companies(ss.token))} US companies. Answers come from their SEC filings, "
           "share prices and news, and every figure is checked.")
    if not ss.messages:
        st.markdown("**Try asking**")
        cols = st.columns(2)
        for i, q in enumerate(EXAMPLES):
            if cols[i % 2].button(q, width="stretch", key=f"example-{i}"):
                ss.pending = q
                st.rerun()

    for m in ss.messages:
        show_message(m)

    if not can_ask:
        st.info("Today's AI budget is used up, so new questions are paused until tomorrow (UTC). "
                "Saved verdict cards in the sidebar still work.", icon=":material/schedule:")
    if question and can_ask:
        with st.spinner("Reading the filings…"):
            reply = answer(question)
        ss.messages.append(reply)
        show_message(reply)


main()
