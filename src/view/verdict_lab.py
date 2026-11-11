"""FinPulseAI verdict lab: run the Phase 4 verdict pipeline and see every step.

    uv run streamlit run src/view/verdict_lab.py

Live runs call the LLM (~$0.01-0.03 each, capped per run) and are saved to
data/runs/; Replay shows any saved run again for free.
"""
import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv()

from agents import runlog  # noqa: E402
from agents.llm import RUN_BUDGET_USD  # noqa: E402
from agents.run import describe  # noqa: E402
from extract.config import TICKERS  # noqa: E402

st.set_page_config(page_title="FinPulseAI verdict lab", layout="wide")
RATING = {"healthy": ("HEALTHY", "green"), "watch": ("WATCH", "orange"), "at_risk": ("AT RISK", "red")}


def esc(text: str) -> str:
    """Streamlit renders "$...$" as LaTeX, and verdicts are full of dollar amounts."""
    return (text or "").replace("$", "\\$")


def _points(points: list[dict], evidence: dict) -> None:
    for p in points:
        refs = " ".join(f"`{e}`" for e in p["evidence_ids"])
        st.markdown(f"- {esc(p['text'])} {refs}")
        if p["figures"]:
            st.caption("  figures: " + "; ".join(
                f"{esc(f['as_written'])} ← {f['evidence_id']}.{f['field']}" for f in p["figures"]))


def show_evidence(ev: dict) -> None:
    kinds = pd.Series([i["kind"] for i in ev["items"]]).value_counts().to_dict()
    st.subheader(f"1 · Evidence: {len(ev['items'])} items")
    st.caption("Gathered by plain code from the warehouse tools; no LLM. " +
               ", ".join(f"{n} {k}" for k, n in kinds.items()))
    for note in ev["notes"]:
        st.warning(esc(note))
    with st.expander("All evidence items"):
        st.dataframe(pd.DataFrame([{"id": i["id"], "kind": i["kind"], "label": i["label"],
                                    "as of": i["as_of"], "source": i["source"]} for i in ev["items"]]),
                     hide_index=True, width="stretch")


def show_cases(run: dict) -> None:
    st.subheader("2 · Bull and Bear (one pass each, in parallel)")
    left, right = st.columns(2)
    for col, side, title in ((left, "bull", "🐂 Bull"), (right, "bear", "🐻 Bear")):
        with col:
            st.markdown(f"**{title}**")
            if run.get(side):
                _points(run[side]["points"], run["evidence"])


def show_votes(run: dict) -> None:
    st.subheader("3 · Judge: 5 independent samples, majority vote")
    votes = run.get("votes") or {}
    cols = st.columns(3)
    for col, r in zip(cols, ("healthy", "watch", "at_risk")):
        col.metric(RATING[r][0], f"{votes.get(r, 0)} of {sum(votes.values()) or 5}")
    for n, s in enumerate(run.get("samples", []), start=1):
        with st.expander(f"Sample {n}: {RATING[s['rating']][0]} · {esc(s['headline'])}"):
            st.markdown(esc(s["summary"]))


def show_check(run: dict) -> None:
    st.subheader("4 · Number check (code, not an LLM)")
    if not run["revisions"]:
        st.success("Every number on the card matched its evidence on the first try.")
    for n, errors in enumerate(run["revisions"], start=1):
        st.warning(f"Check {n}: {len(errors)} problem(s), sent back to the Judge")
        st.code("\n".join(errors))
    if run.get("error"):
        st.error(run["error"])


def show_card(v: dict) -> None:
    label, color = RATING[v["rating"]]
    agree = v["votes"].get(v["rating"], 0)
    st.subheader("5 · Verdict card")
    with st.container(border=True):
        st.markdown(f"### {v['company']} ({v['ticker']})  :{color}[**{label}**]")
        st.caption(f"Confidence: {v['confidence']} · {agree} of {sum(v['votes'].values())} Judge samples agree"
                   + (f" · {v['attempts']} revision(s)" if v["attempts"] else ""))
        j = v["verdict"]
        st.markdown(f"**{esc(j['headline'])}**")
        st.markdown(esc(j["summary"]))
        st.markdown("**Why**")
        _points(j["key_points"], v["evidence"])
        left, right = st.columns(2)
        with left:
            st.markdown("**🐂 Bull**")
            _points(j["bull_points"], v["evidence"])
        with right:
            st.markdown("**🐻 Bear**")
            _points(j["bear_points"], v["evidence"])
        if j["caveats"]:
            st.markdown("**Caveats**")
            for c in j["caveats"]:
                st.markdown(f"- {esc(c)}")
        cited = {e for p in j["key_points"] + j["bull_points"] + j["bear_points"] for e in p["evidence_ids"]}
        items = {i["id"]: i for i in v["evidence"]["items"]}
        st.markdown("**Sources**")
        for e in sorted(cited & set(items), key=lambda e: (e[0], int(e[1:]))):
            src = items[e]["source"]
            link = f"[{esc(items[e]['label'])}]({src})" if src.startswith("http") else esc(items[e]["label"])
            st.markdown(f"- `{e}` {link}")


def show_costs(run: dict) -> None:
    st.subheader("6 · Cost and cache")
    rows = [{"call": c["role"], "effort": c.get("effort"),
             "input": c["usage"].get("input_tokens", 0),
             "cache write": c["usage"].get("cache_creation_input_tokens") or 0,
             "cache read": c["usage"].get("cache_read_input_tokens") or 0,
             "output": c["usage"].get("output_tokens", 0),
             "cost ($)": round(c["cost_usd"], 5), "seconds": c.get("latency_s")} for c in run["calls"]]
    if not rows:
        return
    df = pd.DataFrame(rows)
    read, total_in = df["cache read"].sum(), df[["input", "cache write", "cache read"]].sum().sum()
    a, b, c = st.columns(3)
    a.metric("Total cost", f"${run['cost_usd']:.4f}")
    b.metric("Wall time", f"{run['latency_s']:.0f} s")
    c.metric("Input read from cache", f"{read / total_in:.0%}" if total_in else "n/a")
    st.dataframe(df, hide_index=True, width="stretch")
    st.caption(f"Prompt versions: {run['prompt_versions']}")


def show_run(run: dict) -> None:
    if run.get("evidence"):
        show_evidence(run["evidence"])
        show_cases(run)
        show_votes(run)
        show_check(run)
        if run.get("verdict"):
            show_card(run["verdict"])
        show_costs(run)
    elif run.get("error"):
        st.error(run["error"])


st.title("Verdict lab")
st.caption("Research → Bull and Bear → Judge ×5 → number check → card. Every step, every number, every cent.")

mode = st.sidebar.radio("Mode", ["Replay a saved run (free)", "Run live"])
if mode.startswith("Replay"):
    runs = runlog.saved_runs()
    if not runs:
        st.info("No saved runs yet. Switch to **Run live**, or run `src/agents/run.py BA` in a terminal.")
    else:
        pick = st.sidebar.selectbox("Saved run", runs, format_func=lambda p: p.stem.replace("_", " "))
        show_run(json.loads(pick.read_text()))
else:
    ticker = st.sidebar.selectbox("Company", TICKERS, index=TICKERS.index("BA") if "BA" in TICKERS else 0)
    # \$: a bare "$...$" pair renders as LaTeX in Streamlit markdown.
    st.sidebar.caption(f"About \\$0.01-0.03 per run; stops at \\${RUN_BUDGET_USD:.2f}.")
    if st.sidebar.button(f"Run {ticker} live", type="primary"):
        from agents.graph import stream
        from agents.llm import AnthropicLLM, Spend

        spend = Spend()
        run = runlog.Run(ticker, spend)
        with st.status(f"Analyzing {ticker}…", expanded=True) as status:
            try:
                for node, update in stream(ticker, AnthropicLLM(spend)):
                    run.add(node, update)
                    st.write("✓ " + describe(node, update))
                status.update(label=f"{ticker} done · ${run.cost_usd:.4f}", state="complete")
            except Exception as e:
                run.error = f"{type(e).__name__}: {e}"
                status.update(label=f"{ticker} failed · ${run.cost_usd:.4f}", state="error")
        path = run.save()
        st.caption(f"Saved to {path} (replay it any time for free).")
        show_run(json.loads(path.read_text()))
    else:
        st.info("Pick a company and press **Run live**. Each step appears as it finishes.")
