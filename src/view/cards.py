"""The verdict card in Streamlit, shared by the chat app and the verdict lab.

`detail=True` (the lab) shows evidence ids and which field each number came
from; the chat app shows plain links instead.
"""
import pandas as pd
import streamlit as st

from agents.verifier import format_value

RATING = {"healthy": ("HEALTHY", "green", "✅"), "watch": ("WATCH", "orange", "👀"),
          "at_risk": ("AT RISK", "red", "⚠️")}
# Shown as metrics on the card, from the latest quarter (F1), in plain words.
KEY_METRICS = (("revenue", "Revenue (quarter)"), ("net_income", "Profit (quarter)"),
               ("net_margin", "Profit margin"), ("debt_to_equity", "Debt per $1 of equity"),
               ("cash", "Cash"))


def esc(text: str) -> str:
    """Streamlit renders "$...$" as LaTeX, and verdicts are full of dollar amounts."""
    return (text or "").replace("$", "\\$")


def _link(item: dict, text: str) -> str:
    src = item["source"]
    return f"[{esc(text)}]({src})" if src.startswith("http") else esc(text)


def points(pts: list[dict], evidence: dict, detail: bool = False) -> None:
    items = {i["id"]: i for i in evidence["items"]}
    for p in pts:
        if detail:
            refs = " ".join(f"`{e}`" for e in p["evidence_ids"])
        else:
            refs = " ".join(f"[{e}]({items[e]['source']})" if items[e]["source"].startswith("http") else e
                            for e in p["evidence_ids"] if e in items)
        # No unsafe_allow_html: the text comes from the model and from news.
        st.markdown(f"- {esc(p['text'])} {refs}")
        if detail and p["figures"]:
            st.caption("  figures: " + "; ".join(
                f"{esc(f['as_written'])} ← {f['evidence_id']}.{f['field']}" for f in p["figures"]))


def _metrics(evidence: dict) -> None:
    latest = next((i for i in evidence["items"] if i["id"] == "F1"), None)
    if not latest:
        return
    shown = [(label, latest["values"].get(f), f) for f, label in KEY_METRICS]
    cols = st.columns(len(shown))
    for col, (label, value, field) in zip(cols, shown):
        col.metric(label, format_value(field, value) if value is not None else "not reported")
    st.caption(f"Latest quarter: {esc(latest['label'])}, as of {latest.get('as_of')}")


def show_card(v: dict, detail: bool = False, prices: list[dict] | None = None) -> None:
    label, color, icon = RATING[v["rating"]]
    agree = v["votes"].get(v["rating"], 0)
    j = v["verdict"]
    with st.container(border=True):
        st.markdown(f"### {icon} {esc(v['company'])} ({v['ticker']})  :{color}[**{label}**]")
        st.caption(f"Confidence: {v['confidence']} · {agree} of {sum(v['votes'].values())} independent "
                   "reviews agree" + (f" · {v['attempts']} revision(s)" if v.get("attempts") else ""))
        st.markdown(f"**{esc(j['headline'])}**")
        st.markdown(esc(j["summary"]))
        _metrics(v["evidence"])
        if prices:
            df = pd.DataFrame(prices)[["trade_date", "adj_close_price"]].dropna()
            df = df.rename(columns={"trade_date": "date", "adj_close_price": "share price ($)"}).set_index("date")
            st.line_chart(df, height=180)
        st.markdown("**Why**")
        points(j["key_points"], v["evidence"], detail)
        left, right = st.columns(2)
        with left:
            st.markdown("**🐂 The good**" if not detail else "**🐂 Bull**")
            points(j["bull_points"], v["evidence"], detail)
        with right:
            st.markdown("**🐻 The bad**" if not detail else "**🐻 Bear**")
            points(j["bear_points"], v["evidence"], detail)
        if j["caveats"]:
            st.markdown("**Caveats**")
            for c in j["caveats"]:
                st.markdown(f"- {esc(c)}")
        cited = {e for p in j["key_points"] + j["bull_points"] + j["bear_points"] for e in p["evidence_ids"]}
        items = {i["id"]: i for i in v["evidence"]["items"]}
        with st.expander("Sources"):
            for e in sorted(cited & set(items), key=lambda e: (e[0], int(e[1:]))):
                st.markdown(f"- `{e}` {_link(items[e], items[e]['label'])}")
        st.caption("Every number on this card was checked against the filings by code. Not investment advice.")
