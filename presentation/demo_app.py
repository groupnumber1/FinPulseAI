"""Debate or Vote, on FinPulseAI.

Two tabs replay the saved experiment runs (no API calls, so they're free and
work offline). The Live tab runs 5 agents on one question for real, with a
per-session spending cap.

Run from the repo root (the Live tab needs .env for the API key and Snowflake):
    uv run --env-file .env streamlit run presentation/demo_app.py
"""
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import agent
from run_experiment import N_AGENTS, debate_prompt, kept, majority

RESULTS = Path(__file__).resolve().parent / "results"
RUNS = {
    "Closed-book: agents answer from memory (easy set)": "easy_no_tools",
    "Tool-grounded: agents use the warehouse (easy set)": "full",
    "Tool-grounded: agents use the warehouse (hard set)": "hard",
}
STRATEGIES = {"Debate": "mad", "Conformist debate": "conf"}
LIVE_BUDGET_USD = 0.50
# Measured cost per agent run in the saved runs (results/*/summary.json).
EST_COST_PER_AGENT_USD = {"tools": 0.0014, "no_tools": 0.0004}
QUESTION_SETS = {"Easy set": "questions.json", "Hard set": "questions_hard.json"}

st.set_page_config(page_title="Debate or Vote: FinPulseAI", layout="wide")


@st.cache_data
def load_run(run: str) -> dict:
    d = RESULTS / run
    data = {"questions": json.loads((d / "questions.json").read_text()),
            "summary": json.loads((d / "summary.json").read_text())}
    for name in ("round0", "mad_r1", "mad_r2", "conf_r1", "conf_r2"):
        p = d / f"{name}.json"
        if p.exists():
            data[name] = json.loads(p.read_text())
    config = d / "config.json"
    data["config"] = json.loads(config.read_text()) if config.exists() else {}
    return data


def answer_chip(answer, correct) -> str:
    if answer is None:
        return "✂️ cut off (no final answer)"
    return f"{'✅' if answer == correct else '❌'} ({answer})"


st.title("Debate or Vote, on FinPulseAI")
st.caption("Choi, Zhu & Li, NeurIPS 2025. Five Claude Haiku 5.5 agents per question; every answer is "
           "checked against a key computed from the warehouse. Results and walkthrough replay saved runs; "
           "Live runs the agents for real.")

label = st.sidebar.radio("Experiment", list(RUNS))
run = load_run(RUNS[label])
s = run["summary"]
st.sidebar.markdown(f"**{s['questions']} questions · {s['agents']} agents**")

results_tab, question_tab, live_tab = st.tabs(["Results", "Walk through a question", "Live"])

with results_tab:
    table = pd.DataFrame([{
        "Strategy": x["name"],
        "Accuracy": x["accuracy"],
        "Latency / question (s)": x["latency_s"],
        "Tokens / question": x["tokens"],
        "Cost / question ($)": x["cost_usd"],
        "LLM agent runs / question": x["llm_agent_runs"],
    } for x in s["strategies"]])
    st.dataframe(table.style.format({"Accuracy": "{:.1%}", "Latency / question (s)": "{:.1f}",
                                     "Tokens / question": "{:,.0f}", "Cost / question ($)": "${:.4f}",
                                     "LLM agent runs / question": "{:.1f}"}),
                 hide_index=True, width="stretch")

    left, right = st.columns(2)
    with left:
        st.subheader("Accuracy vs. cost")
        chart = alt.Chart(table).mark_circle(size=160).encode(
            x=alt.X("Tokens / question:Q", scale=alt.Scale(type="log")),
            y=alt.Y("Accuracy:Q", axis=alt.Axis(format="%"), scale=alt.Scale(zero=False)),
            color="Strategy:N", tooltip=list(table.columns))
        st.altair_chart(chart, width="stretch")
    with right:
        st.subheader("Mean agent accuracy by round")
        st.caption("Paper Figure 4: plain debate is a martingale, so this line stays flat on average.")
        rows = [{"Round": i, "Mean agent accuracy": v, "Strategy": name}
                for name, key in STRATEGIES.items()
                for i, v in enumerate(s["dynamics"][key]["mean_agent_accuracy_by_round"])]
        line = alt.Chart(pd.DataFrame(rows)).mark_line(point=True).encode(
            x=alt.X("Round:O"), y=alt.Y("Mean agent accuracy:Q", axis=alt.Axis(format="%"),
                                       scale=alt.Scale(zero=False)), color="Strategy:N")
        st.altair_chart(line, width="stretch")
        for name, key in STRATEGIES.items():
            d = s["dynamics"][key]
            st.markdown(f"**{name}:** {d['corrections']} answers fixed (wrong → right), "
                        f"{d['subversions']} broken (right → wrong)")

with question_tab:
    questions = run["questions"]
    r0 = run["round0"]
    disagreed = [q for q in questions if len({o["answer"] for o in r0[q["id"]]}) > 1]
    only_split = st.checkbox(f"Only questions where agents disagreed ({len(disagreed)})", value=bool(disagreed))
    pool = disagreed if only_split and disagreed else questions
    q = st.selectbox("Question", pool, format_func=lambda q: f"{q['id']}: {q['question']}")
    correct = q["answer"]

    st.markdown(f"### {q['question']}")
    st.markdown("  \n".join(f"**({'ABCDE'[i]})** {opt}" + ("  ← correct" if 'ABCDE'[i] == correct else "")
                            for i, opt in enumerate(q["options"])))
    with st.expander("Answer key evidence (from the warehouse)"):
        st.json(q["evidence"])

    limit = run["config"].get("max_tokens", 2000)

    def show_round(title: str, outputs: list[dict]):
        vote = majority([o["answer"] for o in outputs])
        counts = Counter(o["answer"] for o in outputs if o["answer"])
        st.markdown(f"#### {title}: majority **({vote})** {'✅' if vote == correct else '❌'} "
                    f"· votes {dict(counts)}")
        cols = st.columns(N_AGENTS)
        for i, (col, o) in enumerate(zip(cols, outputs)):
            with col:
                st.markdown(f"**Agent {i + 1}**  \n{answer_chip(o['answer'], correct)}")
                if o["answer"] is None:
                    st.caption(f"Reply hit the {limit:,}-token limit before its final answer, "
                               "so it doesn't vote.")
                if o.get("kept"):
                    st.caption("kept: matched the majority")
                else:
                    st.caption(f"{o['tool_calls']} tool calls · {o['latency_s']:.1f}s · "
                               f"{o['usage']['input_tokens'] + o['usage']['output_tokens']:,} tokens")
                with st.expander("reasoning"):
                    st.write(o["text"] or "(no text: cut off at the token limit)")
                    if o["answer"] is None and o["text"]:
                        st.caption("✂️ ...cut off here.")

    show_round("Independent answers (round 0)", r0[q["id"]])
    strategy = st.radio("Then", list(STRATEGIES), horizontal=True)
    key = STRATEGIES[strategy]
    for t in (1, 2):
        if f"{key}_r{t}" in run:
            show_round(f"{strategy}, round {t}", run[f"{key}_r{t}"][q["id"]])


def _warehouse_ready():
    # Check the cache itself, not a remembered flag: Streamlit re-imports agent.py
    # when files change, which empties the cache.
    if not agent._cache:
        with st.spinner("Loading the warehouse (once)..."):
            agent.warm_cache()


def live_round(title: str, jobs: list, correct: str) -> list[dict]:
    """Run one round live; cards fill in as each agent finishes."""
    st.markdown(f"#### {title}")
    cols = st.columns(N_AGENTS)
    slots = [col.empty() for col in cols]
    results = [job if isinstance(job, dict) else None for job in jobs]
    for i, r in enumerate(results):
        slots[i].markdown(f"**Agent {i + 1}**  \n" + (f"{answer_chip(r['answer'], correct)}  \nkept: matched the majority"
                                                       if r else "⏳ thinking..."))
    with ThreadPoolExecutor(N_AGENTS) as pool:
        futures = {pool.submit(agent.run, job): i for i, job in enumerate(jobs) if isinstance(job, str)}
        for f in as_completed(futures):
            i = futures[f]
            r = results[i] = f.result()
            st.session_state.live_spent += r["cost_usd"]
            slots[i].markdown(f"**Agent {i + 1}**  \n{answer_chip(r['answer'], correct)}  \n"
                              f"{r['tool_calls']} tool calls · {r['latency_s']:.1f}s · \\${r['cost_usd']:.4f}")
    vote = majority([r["answer"] for r in results])
    st.markdown(f"**Majority vote: ({vote})** {'✅' if vote == correct else '❌'} · "
                f"votes {dict(Counter(r['answer'] for r in results if r['answer']))}")
    return results


with live_tab:
    st.session_state.setdefault("live_spent", 0.0)
    spent = st.session_state.live_spent
    st.caption(f"Runs 5 Claude Haiku 5.5 agents for real. Spent this session: \\${spent:.4f} "
               f"of a \\${LIVE_BUDGET_USD:.2f} cap.")
    if not os.getenv("ANTHROPIC_API_KEY"):
        st.warning("ANTHROPIC_API_KEY isn't set. Start the app with "
                   "`uv run --env-file .env streamlit run presentation/demo_app.py`.")
    else:
        c1, c2 = st.columns(2)
        set_name = c1.radio("Question set", list(QUESTION_SETS), horizontal=True, key="live_set")
        mode = c2.radio("Agents", ["From memory (closed-book)", "With warehouse tools"], horizontal=True,
                        key="live_mode")
        use_tools = mode == "With warehouse tools"
        bank = json.loads((Path(__file__).resolve().parent / QUESTION_SETS[set_name]).read_text())["questions"]
        lq = st.selectbox("Question", bank, format_func=lambda q: f"{q['id']}: {q['question']}", key="live_q")
        debate_style = st.radio("After voting", ["Vote only", "+1 round of debate", "+1 round of conformist debate"],
                                horizontal=True, key="live_debate")
        rounds = 1 if debate_style == "Vote only" else 2
        estimate = EST_COST_PER_AGENT_USD["tools" if use_tools else "no_tools"] * N_AGENTS * rounds * (
            1.7 if rounds == 2 else 1)  # debate prompts are longer
        st.markdown(f"Estimated cost: **at most ~\\${estimate:.3f}**"
                    + (" (agents that already agree with the majority skip the debate)"
                       if debate_style.endswith("conformist debate") else ""))
        over = spent + estimate > LIVE_BUDGET_USD
        if over:
            st.error("Session spending cap reached. Restart the app to reset it.")
        if st.button("Run live", type="primary", disabled=over):
            agent.USE_TOOLS = use_tools
            if use_tools:
                _warehouse_ready()
            correct = lq["answer"]
            st.markdown(f"### {lq['question']}")
            st.markdown("  \n".join(f"**({'ABCDE'[i]})** {opt}" + ("  ← correct" if "ABCDE"[i] == correct else "")
                                    for i, opt in enumerate(lq["options"])))
            r0 = live_round("Independent answers", [agent.format_question(lq)] * N_AGENTS, correct)
            if rounds == 2:
                conformist = debate_style.endswith("conformist debate")
                maj = majority([r["answer"] for r in r0])
                jobs = [kept(r) if conformist and r["answer"] == maj else debate_prompt(lq, r0, i)
                        for i, r in enumerate(r0)]
                live_round("Conformist debate, round 1" if conformist else "Debate, round 1", jobs, correct)
            st.success(f"Done. This run cost \\${st.session_state.live_spent - spent:.4f}.")
