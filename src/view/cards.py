"""The verdict card in Streamlit, shared by the chat app and the verdict lab.

`detail=True` (the lab) shows evidence ids and which field each number came
from; the chat app shows plain links instead. No unsafe_allow_html anywhere:
the text comes from the model and from news.
"""
import altair as alt
import pandas as pd
import streamlit as st

from agents.verifier import format_value

# rating -> (label, badge colour, icon)
RATING = {"healthy": ("HEALTHY", "green", ":material/check_circle:"),
          "watch": ("WATCH", "orange", ":material/visibility:"),
          "at_risk": ("AT RISK", "red", ":material/warning:")}
# Shown as metrics on the card, from the latest quarter (F1), in plain words.
KEY_METRICS = (
    ("revenue", "Revenue (quarter)", "Total sales in the latest quarter."),
    ("net_income", "Profit (quarter)", "What is left after all costs and taxes. Negative means a loss."),
    ("net_margin", "Profit margin", "The share of each sales dollar kept as profit."),
    ("debt_to_equity", "Debt to equity", "Long-term debt for each $1 of the owners' stake. Higher means more borrowed money."),
    ("cash", "Cash", "Cash and cash equivalents at the end of the quarter."),
)


def short_value(field: str, value: float | None) -> str:
    """A card metric, short enough for a third of the card: 3 significant
    figures for money ("-$116M", "$24.2B", "$9.50B"). Display only: the
    evidence the model sees keeps format_value's full precision."""
    if value is None:
        return "n/a"
    if field in ("revenue", "net_income", "cash"):
        for size, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
            if abs(value) >= size:
                n = abs(value) / size
                digits = 2 if n < 10 else 1 if n < 100 else 0
                return f"{'-' if value < 0 else ''}${n:.{digits}f}{unit}"
        return f"{'-' if value < 0 else ''}${abs(value):,.0f}"
    return format_value(field, value)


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
        st.markdown(f"- {esc(p['text'])} {refs}")
        if detail and p["figures"]:
            st.caption("  figures: " + "; ".join(
                f"{esc(f['as_written'])} ← {f['evidence_id']}.{f['field']}" for f in p["figures"]))


def _metrics(evidence: dict) -> None:
    latest = next((i for i in evidence["items"] if i["id"] == "F1"), None)
    if not latest:
        return
    shown = [(label, hint, latest["values"].get(f), f) for f, label, hint in KEY_METRICS]
    # Rows of 3: five in one row cut the numbers off ("$24.…") in the chat column.
    for row in (shown[:3], shown[3:]):
        for col, (label, hint, value, field) in zip(st.columns(3), row):
            col.metric(label, short_value(field, value), border=True,
                       help=hint if value is not None else
                       hint + " Not available for this quarter: not reported, or not meaningful "
                              "(for example when equity is negative).")
    st.caption(f"Latest quarter: {esc(latest['label'])}, period ended {latest.get('as_of')}")


def price_chart(prices: list[dict]) -> None:
    df = pd.DataFrame(prices)[["trade_date", "adj_close_price"]].dropna()
    if len(df) < 2:
        return
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    # Latest close only: the 1-year return lives in the card's points (252
    # trading days, as in the warehouse), and a second % here could disagree.
    latest = df["adj_close_price"].iloc[-1]
    st.markdown(f"**Share price, last 12 months** · latest close {esc(f'${latest:,.2f}')}")
    chart = alt.Chart(df).mark_line(strokeWidth=2).encode(
        x=alt.X("trade_date:T", title=None, axis=alt.Axis(format="%b %Y", tickCount=6, grid=False)),
        y=alt.Y("adj_close_price:Q", title="USD", scale=alt.Scale(zero=False)),
        tooltip=[alt.Tooltip("trade_date:T", title="Date", format="%b %d, %Y"),
                 alt.Tooltip("adj_close_price:Q", title="Close", format="$,.2f")],
    ).properties(height=190)
    st.altair_chart(chart, width="stretch")
    st.caption(f"Adjusted close from Yahoo Finance, {df['trade_date'].iloc[0]:%b %d, %Y} "
               f"to {df['trade_date'].iloc[-1]:%b %d, %Y}.")


def card_title(v: dict) -> str:
    """One line for a collapsed card: company, rating and confidence."""
    label, color, icon = RATING[v["rating"]]
    return (f"{esc(v['company'])} · {v['ticker']}  :{color}-badge[{icon} {label}]  "
            f":gray-badge[{v['confidence'].capitalize()} confidence]")


def history_line(changes: list[dict]) -> str:
    """'Rated WATCH since Nov 11', or 'Rating history: WATCH (Nov 11) → HEALTHY (Nov 20)'."""
    from datetime import date

    def day(d: str) -> str:
        return f"{date.fromisoformat(d):%b} {int(d[8:10])}"
    if not changes:
        return ""
    if len(changes) == 1:
        return f"Rated {RATING[changes[0]['rating']][0]} since {day(changes[0]['since'])}"
    return "Rating history: " + " → ".join(f"{RATING[c['rating']][0]} ({day(c['since'])})" for c in changes[-4:])


def show_card(v: dict, detail: bool = False, prices: list[dict] | None = None,
              history: list[dict] | None = None) -> None:
    label, color, icon = RATING[v["rating"]]
    agree, total = v["votes"].get(v["rating"], 0), sum(v["votes"].values())
    j = v["verdict"]
    with st.container(border=True):
        st.markdown(f"#### {esc(v['company'])} · {v['ticker']}")
        revised = f" · {v['attempts']} revision(s)" if v.get("attempts") and detail else ""
        st.markdown(f":{color}-badge[{icon} {label}] "
                    f":gray-badge[{v['confidence'].capitalize()} confidence · {agree} of {total} reviews agree]"
                    + revised)
        if history and (line := history_line(history)):
            st.caption(line)
        st.markdown(f"**{esc(j['headline'])}**")
        st.markdown(esc(j["summary"]))
        _metrics(v["evidence"])
        if prices:
            price_chart(prices)

        st.markdown("##### Why")
        points(j["key_points"], v["evidence"], detail)
        left, right = st.columns(2, gap="medium")
        with left:
            st.markdown("##### Bull case" if detail else "##### Strengths")
            points(j["bull_points"], v["evidence"], detail)
        with right:
            st.markdown("##### Bear case" if detail else "##### Concerns")
            points(j["bear_points"], v["evidence"], detail)

        if j["caveats"]:
            with st.expander(f"Limitations of this analysis ({len(j['caveats'])})", icon=":material/info:"):
                for c in j["caveats"]:
                    st.markdown(f"- {esc(c)}")
        cited = {e for p in j["key_points"] + j["bull_points"] + j["bear_points"] for e in p["evidence_ids"]}
        items = {i["id"]: i for i in v["evidence"]["items"]}
        with st.expander(f"Sources ({len(cited & set(items))})", icon=":material/description:"):
            for e in sorted(cited & set(items), key=lambda e: (e[0], int(e[1:]))):
                st.markdown(f"- `{e}` {_link(items[e], items[e]['label'])}")
        # Every story the agents read, cited or not, so a reader can see what
        # the news said even when no point on the card is built on it.
        news = sorted((i for i in v["evidence"]["items"] if i["id"].startswith("N")), key=lambda i: int(i["id"][1:]))
        if news:
            with st.expander(f"News considered ({len(news)})", icon=":material/newspaper:"):
                for i in news:
                    used = " · *used above*" if i["id"] in cited else ""
                    st.markdown(f"- `{i['id']}` {_link(i, i['label'].removeprefix('News, '))}{used}")
                st.caption("Recent stories from allow-listed news sites, found with Tavily. "
                           "News is context: the rating rests on the filings.")
        st.caption("Every figure checked against its source · Not investment advice")
