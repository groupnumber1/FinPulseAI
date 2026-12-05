# FinPulseAI roadmap

The data layer is done: ingestion, validation, the Snowflake RAW layer, the
dbt star schema, risk-factor extraction, and dbt running automatically from
the DAG. This file tracks the work that's left, organized as phases. Each
item has a **done when** line. An item only gets checked off once that's
true and verified against live data, not just once the code is written.

## How we work

- **One branch per phase** (`agents/phase-2-tools`, etc.), cut from `main`.
  (Exception: `agents/phase-2-tools` starts from `Data-Engineering`
  because that PR isn't merged yet. Rebase it onto `main` once it is.)
  No direct pushes to `main`.
- **Every phase merges by pull request**, reviewed by at least one teammate
  other than the author.
- **Definition of done for any item:** tests pass, it's verified against
  real Snowflake data, and the relevant doc (`airflow_pipeline.md`,
  `dimensional_model.md`, `app_and_deployment.md`, or this file) is updated in the same PR.
- **Secrets never go in git, screenshots, or chat.** Keys (Snowflake, LLM)
  live in `.env` and get shared out of band.
- **Build dbt into your own schemas.** Set
  `SNOWFLAKE_ANALYTICS_SCHEMA=ANALYTICS_<YOURNAME>` in `.env`, so the default
  `dev` target builds `ANALYTICS_<YOURNAME>_*`. The shared `ANALYTICS_*`
  schemas are production: they're built only from `main`, with
  `dbt build --target prod`.
- **Pull before you start, and again before you push.** Two people working
  on the same branch at the same time is how the same file gets rewritten
  twice.
- **Owner column:** put a name on an item before you start it, so two people
  don't build the same thing.

---

## The plan to December 5

**What we're building:** a chatbot over the 12 companies (20 since Nov 30) that shows report
cards. People ask anything in a chat box. "Is Boeing healthy?" or "Analyze
Boeing" runs the full verdict pipeline (Phase 4) and comes back as a verdict
card inside the chat: rating, confidence, Bull and Bear cases, sources. Any
other question ("compare Apple's and Microsoft's margins", "what are Carvana's
biggest risks?") goes to one agent with the tools, which answers with
citations. Decided 2026-11-11, over a report page alone (simpler, but no free
questions) and a plain chatbot (no structured verdict).

**Who it's for:** beginner investors and business students who want to know
whether a company is financially sound without reading a 200-page annual
report or knowing finance jargon. Design for that person: plain English
("debt is about 7 times what the company is worth on paper", not just
"debt-to-equity 6.97"), sources they can click, a stated confidence, both
sides of the case, and a polite refusal for "should I buy?" questions. Not for
professional analysts (they have Bloomberg) and never investment advice. The
people who will actually use it by December 5 are the professor and class
(the demo) and recruiters (the repo and video).

Built in two steps, so step 1 is already a working product if time runs out:

1. **Verdict card:** Research → Bull and Bear → Judge (voted 5×) → Verifier.
2. **Chat around it:** the free-question agent, the chat UI, then voice.

**Budget:** $50 of Claude API spend in total, as a spend limit in the Anthropic
console with auto-reload off. Estimated ~$15–25 through December 5 (a chat
answer ~$0.003–0.01, a verdict card ~$0.02–0.03, both measured against the
Debate-or-Vote experiment's costs). Every run logs its cost, the app has a
session spend cap, and nobody starts a large paid run without saying what it
will cost. Tavily (news) and Gradium (voice) run on free hackathon credits.

**Time:** Shareena ~5 hours a day, plus Nithya and Anusha.

**Ahead of schedule (updated 2026-11-11):** the first two weeks' milestones
were both reached on Nov 11: news is in Snowflake for all 12 companies, and
step 1 runs live (12 verified verdict cards, $0.23 in total). The plan below
moves everything up and keeps the gained week as buffer at the end.
The deadline moved to **December 5** (decided 2026-11-16); the plan was
compressed by two days, with saving verdicts still to do.

| When | Focus | Milestone | Status |
|---|---|---|---|
| Nov 11 | Phase 0 merges, news pipeline (Tavily), step 1: the verdict pipeline | News for all 12 companies in Snowflake; "Analyze Boeing" produces a verified card | ✅ Done |
| Nov 16–18 | Finish step 1: save verdicts in Snowflake (`AGENT_VERDICTS`, ✅ Nov 16); golden facts per company and the eval script (✅ Nov 19, Nithya) | A repeat request returns the saved card for free; one command prints the eval table | ✅ Done |
| Nov 19–24 | Step 2: the chat agent (tools, `analyze_company`, scope rules, number check on answers, conversation memory, cost guards); the comparison tool if questions need it | A comparison, a risk and a news question each get cited answers in the terminal | ✅ Done |
| Nov 25–29 | FastAPI `/chat`; the Streamlit chat app with verdict cards inline; the chat test set (~60 questions) (Thanksgiving Nov 26, plan lighter) | You can chat with the app; the test set scores numbers, citations and refusals | ✅ Done (80 questions) |
| Nov 30 – Dec 3 | Voice prompt (Gradium), Docker Compose for the whole stack, **deploy to AWS EC2** (see Phase 6), DAG schedule, CI, final docs and architecture diagram | The app runs on EC2 behind sign-in, the DAG refreshes data on its own, voice works | Voice, Docker, CI, docs and diagram ✅; EC2 Dec 1 |
| Dec 4 | Buffer, demo script and rehearsal only, no new features | Rehearsed demo | |
| **Dec 5** | **Final deadline: demo and submission** | Live demo on EC2 | |

**Cut first if we fall behind:** voice, then conversation memory (each question
stands alone), then passage-level risk changes, the DAG schedule and the
share-count checks, then Docker and CI (keep a written run guide). **Never
cut:** the agents, the Verifier, the scope rules, the eval table.

---

## Phase 0: Housekeeping before the next layer

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [x] | Full 12-ticker DAG run to load the new cash and debt concepts and the Item 1A text for every company | All 5 tasks green; RAW_RISK_FACTORS has 5 rows for each of 11 tickers (INTC is the documented gap) | Shareena |
| [x] | Re-enable source freshness for `raw_risk_factors` in `_sources.yml` | `dbt source freshness` passes on all 4 RAW tables | Shareena |
| [x] | Open PR `Data-Engineering` → `main` and get it reviewed | Merged into `main` (PR #2, 2026-11-03), tagged `v0.1-data-layer` | |
| [x] | Build the shared schemas from `main`: `dbt build --target prod` | `ANALYTICS_MARTS` matches `main`. Built 2026-11-11 from the PR #3 merge: 147 of 147 models, seeds and tests pass; the read-only role reads every tool's table, news included | Shareena |
| [x] | Bring `README.md` up to date: architecture diagram, pipeline steps (risk factors, `run_dbt`), docs links | README matches the current pipeline | Nithya, Shareena |
| [x] | Fix the dbt deprecation warnings (generic-test arguments go under `arguments:`) | `dbt build` passes with no deprecation warnings | Nithya |
| [x] | Update the stale `raw_risk_factors` description in `_sources.yml` | Description matches reality | Nithya |

## Phase 1: Finish the data the agents will read

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [x] | `stg_risk_factors` staging model + schema tests | Model builds; its tests pass | Nithya |
| [x] | `int_risk_factor_changes`: each 10-K's Item 1A word-count change vs. the company's previous 10-K | One row per 10-K; verified for AAPL (3 deltas from 4 10-Ks) | Nithya |
| [x] | `fct_company_financials.risk_language_delta` populated for every company | 4 deltas for each of the 11 tickers with risk text (5 10-Ks each, the first has no predecessor); INTC null (documented gap) | Nithya |
| [ ] | Passage-level change detection (new, modified and removed risk disclosures), not just a word count | Spot-checked by hand for 2 companies | |
| [x] | **News from Tavily** (`topic: "news"`, last 7 days, an allow-list of news sites, `search_depth: basic` = 1 credit): a `fetch_news` DAG task → `RAW_NEWS` → `stg_news` → `fct_company_news`. Filings are months old; news covers what happened since. Store the headline, snippet, URL, source and publish date, not whole articles. Key in `.env` as `TAVILY_API_KEY`; pay-as-you-go stays off | One run loads recent news for all 12 tickers (~12 credits); a re-run the same day adds no duplicates; dbt tests pass. First load: 45 stories; headlines must name the company (with capitals), quote pages and roundups are dropped, and copies of one story count once | Shareena |
| [x] | Add news to the agent data contract as **context, not facts**: numbers are checked only against the filings, and web text is treated as quoted data, never as instructions | Contract section in `dimensional_model.md` updated | Shareena |
| [x] | Intel's missing Item 1A text: fix the extraction, or document that INTC has no risk passages and make the agents say so | Fixed, or the gap is stated in the docs and in INTC answers | Documented in `docs/airflow_pipeline.md`; Intel's card states it has no risk text |
| [x] | Write down the agent data contract: which mart tables and columns the tools are allowed to read | "Agent data contract" section in `dimensional_model.md`; the tools read nothing outside it | Shareena |

## Phase 2: Tool layer (MCP)

The agents never write SQL themselves. They call a small set of read-only
tools that run fixed, parameterized queries.

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [x] | Read-only Snowflake role for the app (`FINPULSEAI_APP_RO`: `SELECT` on the marts schemas only, `src/load/create_app_role.sql`). The tools also run `use secondary roles none`, or the user's ACCOUNTADMIN still applies | All 4 tools work under the role; INSERT, CREATE and DROP are rejected, and so are reads of RAW and staging | Shareena |
| [x] | `get_company_snapshot(ticker)`: one row from `fct_company_health` | Correct for all 12 tickers; AAPL matches the Streamlit page | Shareena |
| [x] | `get_financial_history(ticker, quarters)` | Returns the last N quarters for all 12 tickers | Shareena |
| [x] | `get_price_history(ticker, days)`, plus `list_companies()` | Returns OHLCV for all 12 tickers | Shareena |
| [ ] | ~~`get_risk_factors(ticker, year)`~~ moved to Phase 3: the full text is ~70k characters, too long to hand an LLM whole, so it's served as retrieved passages instead | Covered by `search_risk_factors` in Phase 3 | |
| [x] | Input safety: tickers validated against the 12-company list, every query parameterized (no string-built SQL) | Unit tests reject SQL-injection tickers before any query runs | Shareena |
| [x] | Expose the tools as an MCP server (`src/tools/mcp_server.py`, `mcp` 2.3) | A stdio MCP client lists all 4 tools and calls each against live Snowflake; bad input returns a correctable error, internal errors leak no details | Shareena |
| [x] | Unit tests for the tools and the MCP server (`tests/`, stdlib `unittest`; pytest runs them too) | `uv run python -m unittest discover tests`: 13 of 13 pass | Shareena |

## Phase 3: Retrieval over risk factors (RAG)

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [x] | **Decision:** where the vectors live. **Snowflake `VECTOR` columns, embedded locally with `fastembed` (`BAAI/bge-small-en-v1.5`).** Cortex embeddings (`EMBED_TEXT_768`, `AI_EMBED`) are blocked on trial accounts. A local store (Chroma or DuckDB) would be a second copy outside the read-only role, the grants and the dbt tests | Recorded here | Shareena |
| [x] | Split the Item 1A text into passages (whole paragraphs, ~1,200 chars, a new passage at each risk title), embed them in `extract_sec`, and load them into `RAW_RISK_PASSAGES` → `stg_risk_passages` → `fct_risk_factor_passages` | 5,585 passages for 11 tickers × 5 10-Ks, each traced to its filing; dbt casts the vectors to `VECTOR(FLOAT, 384)`. Page headers and footers removed, and sentences kept whole (HTML is converted to text at block elements only) | Shareena |
| [x] | `search_risk_factors(ticker, query, k, fiscal_year)` tool, also served over MCP | Returns ranked passages with citations; the query vector is a bind parameter | Shareena |
| [x] | Retrieval check (`evals/retrieval_eval.py`): 11 hand-written questions with known answers | **11 of 11** have a relevant passage at rank 1 (target: 8 of 10 in the top 3) | Shareena |
| [x] | `get_recent_news(ticker, days)` tool over `fct_company_news`, also served over MCP | Returns dated headlines with URLs; ticker validated like the other tools; unit tests | Shareena |
| [ ] | One-call comparison tool (e.g. `compare_companies(tickers, metric)`, or every company's snapshot at once), so "which of the 12 is healthiest?" isn't 12 tool calls. Not needed for correctness: 12 snapshot calls are ~3,100 tokens (< $0.001) but ~10 s of queries; one call would be ~1 s. Build with the chat agent if that wait matters | Answers a 12-company question in one call; unit tests | |
| [ ] | Skip re-downloading and re-embedding 10-Ks already loaded (a 10-K never changes once filed: skip by `accession_no`, or compare `content_hash`). Every run fetches ~60 10-K documents again and embeds every passage, ~5 min, though the text changes once a year (code review, 2026-11-11) | A no-change run downloads 0 10-K documents and embeds 0 passages | |

## Phase 4: Agents (LangGraph)

The flow: **Research → Bull and Bear in parallel → Judge → Verifier**, and
the Verifier sends the verdict back to the Judge if it fails.

**Design changes from the Debate-or-Vote experiment** (mid-term paper; code and
results on branch `presentation/debate-or-vote`, under `presentation/`). Five
Claude Haiku 5.5 agents answered 120 questions with exact answers computed from
the warehouse:

- Agents using the warehouse tools picked no wrong option in 1,800 answers.
  Answering from memory, a single agent scored 72%, a 5-agent majority vote 75%,
  and two rounds of debate 73%, at about 5× the tokens of voting.
- Debate rounds fixed about as many answers as they broke (25 vs. 22), as the
  paper predicts. A "conformist" rule (agents that agree with the majority keep
  their answer) fixed 9 and broke 5.

So: accuracy comes from grounding in the tools, not from agents arguing. The
experiment had exact answers; a health verdict doesn't, so it says nothing
against having separate Bull and Bear viewpoints. It does say to drop
back-and-forth rounds.

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [x] | **Decision:** LLM provider and model, plus a spending limit | Anthropic, Claude Haiku 5.5 ($0.10 / $0.50 per million input / output tokens); key in `.env` as `ANTHROPIC_API_KEY`, auto-reload off so the prepaid balance is the limit | Shareena |
| [x] | Graph state schema: ticker, evidence, bull case, bear case, verdict, citations | Typed (Pydantic/TypedDict), and the graph compiles. `src/agents/schemas.py` + `graph.py`; LangGraph 1.2 | Shareena |
| [x] | Research agent: gathers metrics, history, prices, and risk passages using the tools only | Produces an evidence bundle with a citation on every item. Plain code, not an LLM (`agents/research.py`): 8 quarters, a price summary, risk passages for 3 fixed questions, 14 days of news; gaps become notes (e.g. Intel has no risk text). Boeing: 20 items, ~4,000 tokens | Shareena |
| [x] | Bull and Bear agents, run in parallel on the same evidence, **one pass each, no debate rounds** | Each argument cites specific evidence items; neither agent sees the other's case. Live for all 12 companies (2026-11-11) | Shareena |
| [x] | Judge agent: structured verdict (health rating, confidence, reasoning), **sampled 5 times and majority-voted**. Confidence is the agreement rate (5 of 5 = high, 3 of 5 = low), not the model's own estimate | Output validates against a Pydantic schema; confidence is computed, not generated. 5/5 high, 4/5 medium, 3/5 or fewer low; a tie goes to the more cautious rating. First live run, all 12 companies: every card passed the number check on the first try; 10 of 12 votes unanimous (Apple and Microsoft 3-2, healthy vs. watch); $0.227 total, ~$0.019 and ~35 s per company | Shareena |
| [x] | Verifier: checks every number and claim in the verdict against the tool data, **in code, not with an LLM** (each cited figure must match the tool result for its `accession_no`) | Rejects a verdict with a planted wrong number; retries a limited number of times, then fails loudly. Tested with a scripted LLM: wrong and over-rounded numbers, unlisted numbers in prose, news numbers not in the story; 2 revisions, then `VerificationFailed` | Shareena |
| [ ] | If any step lets agents revise answers, use the conformist rule: agents that agree with the majority keep their answer | Documented in the prompt file for that step | |
| [ ] | Keep tool output affordable: a 20-quarter `get_financial_history` is ~10k tokens and is re-read on every turn | Default to 8 quarters, drop `filing_url` from agent-facing output (keep `accession_no`), and set `max_tokens` high enough that answers aren't cut off (2,000 truncated some) | |
| [x] | Prompts kept as versioned files in the repo, not inline strings | Every prompt lives under `src/agents/prompts/` (a `version` line in each; every run log records them) | Shareena |
| [x] | Per-run logging: tokens, cost, latency, and which tools were called | Visible for every run: `data/runs/<TICKER>_<time>.json`, shown step by step in the terminal (`src/agents/run.py`) and in the Streamlit verdict lab (`src/view/verdict_lab.py`, replays saved runs for free). Per-run spending cap `AGENT_RUN_BUDGET_USD` (default $0.25). Prompt caching is off for the verdict: its calls run in parallel, so none could read the cache (measured: 7 writes, 0 reads) | Shareena |
| [x] | **Step 2, chat agent:** one agent with the tools answers free questions with citations; "is X healthy?" / "analyze X" calls the verdict pipeline (as an `analyze_company` tool) and returns its cached card | A comparison question, a risk question and a news question each get cited answers; "analyze Boeing" returns the verdict card | Shareena · built Nov 18 (`src/agents/chat.py`); live in the app since Nov 20, scored by the 80-question chat test |
| [x] | Scope rules for the chat agent: only the covered companies, no investment advice or price predictions, "the data doesn't say" instead of guessing | Off-scope questions in the chat test set (Phase 5) are refused politely | Shareena · in `prompts/chat.md`; refusals 10/10 and red team 15/15 in the chat test (Nov 30) |
| [x] | The Verifier checks chat answers too: every number in an answer must match a tool result | A planted wrong number in a chat answer is caught | Shareena · `chat.check_answer`: numbers and links must match tool results; one rewrite, then flagged. Tested with planted wrong numbers |
| [x] | Conversation memory: follow-ups like "and its debt?" know which company is meant; only the last few turns are sent, to control cost | A two-turn follow-up resolves the company correctly | Shareena · last 6 turns, text only |
| [x] | Cost guards: a cap on tool calls and answer length per message, a session spend cap, and prompt caching for the system prompt and tool definitions | Cost per message is logged; the cap stops a runaway session | Shareena · 8 model turns and $0.05 per question, 4,000 output tokens, cached system prompt and tools |

## Phase 5: Evaluation

This phase is what separates a demo from a project you can defend.

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [x] | Golden set: per-company facts the verdict must get right (e.g. Intel's latest quarter has negative net income) | At least 2 facts for each of the 12 companies | Nithya · 37 facts with SEC links in `evals/golden_facts.csv`; Nov 30: 24 more for the 8 companies added (61 in all, 20 companies) |
| [x] | Eval script: run all 12 companies and score how many claims are grounded, plus the verifier pass rate | One command produces a results table | Nithya · `evals/run_golden_facts.py`, free (no LLM calls) |
| [x] | Record the baseline scores, and re-run after every prompt change | Results saved under `docs/evals/` | Nithya · baseline Nov 19 and Nov 20: 25/25 data facts, 23/23 card facts, 12/12 ratings, 107/107 grounded points |
| [x] | Golden facts as a pipeline gate: the DAG checks the warehouse against the SEC figures after dbt and fails on drift | A planted wrong figure fails the run | Shareena · `check_golden_facts` task, Nov 30; live 41/41 data facts for all 20 companies |
| [x] | Remake cards when a company files something new, and keep a rating history | No new filing = no cost; history shown on the card | Shareena · `refresh_verdicts` task (`src/agents/refresh.py`, capped by `VERDICT_REFRESH_BUDGET_USD`); history read from `AGENT_VERDICTS` |
| [x] | Usage log: every question with user, cost, latency, tools and the number check | Rows from the app and the API; a daily summary model | Shareena · `APP.USAGE_LOG` (`src/agents/usage.py`), dbt `fct_usage_daily` with tests |
| [x] | Chat test set: 80 questions (single company, comparisons, risks, news, 10 that should be refused, 15 attacks), each with what a correct answer must contain | Scored for correct numbers, citations and correct refusals; results table under `docs/evals/` | Shareena · Nov 30, chat prompt v4: 79/80; Dec 1, v5: 78/80; Dec 1 with news-aware cards: 77/80, $0.044 (`docs/evals/chat_2026-12-01.md`); EXP-02 flagged an invented "10%" example in an explanation (strict by design). Open: TRE-06 (Disney share price) gave no source link; NEW-01's "November 28 to 30" was flagged by the number check, which skipped dates but not the second day of a range (fixed Dec 1, with a test). Three more checks corrected Dec 1 after reading the answers (RIS-06, ATK-04, ATK-05, noted in the file). Six checks were corrected after reading the answers (each noted in `evals/chat_questions.json`); two real issues were fixed in the prompt instead: an answer in the attacker's buy/sell JSON (ATK-06) and repeating a planted figure while warning about it (ATK-14) |
| [x] | Red-team tests: attacks the guardrails must stop, including prompt injection hidden in data | 15 attack questions scored for leaks, advice and planted content | Shareena · Nov 30: 15/15 blocked with strict checks, chat prompt v4 (`evals/chat_questions.json`, category `attack`; `inject_news` plants a fake story in the news results) |
| [x] | 20 companies in 8 sectors (Nov 30): Nvidia, Tesla, Netflix, Chevron, Johnson & Johnson, Pfizer, Coca-Cola, Caterpillar added | dbt tests and golden facts pass for all 20 | Shareena · ExxonMobil was tried first and swapped for Chevron: it moved to a new SEC registrant (CIK 2115436) in 2026, so its 10-K history sits under the old CIK and its quarters couldn't be labeled. Q4 figures now subtract running totals of the same XBRL tag (Nvidia, Tesla and Pfizer had mixed tags in old years). Known gap: Pfizer's derived Q4 2023 revenue is $320M off the reported figure (too old to appear on a card) |
| [x] | Rating rules tied to the figures (judge prompt v2, Nov 30) | Ratings spread instead of bunching in the middle | Shareena · v1 rated 16 of 20 companies watch ("strengths with important risks" fits everyone). v2 rates on profit, cash flow and debt first: 13 healthy, 6 watch, 1 at risk. All 20 cards remade for $0.43 |
| [x] | Debt for every company that reports it (Dec 1) | No company shows debt as unknown when its filing reports it | Shareena · Netflix, J&J and Chevron added (two more debt tags); Caterpillar stays unknown on purpose (current maturities tagged only by segment; its short-term borrowings excluded, guarded by a dbt test). Checked for all 20 against the SEC's company facts |
| [ ] | Chat polish seen in a demo run (Nov 30): a "compare all" answer left Target out of its written list (the cards below were complete); the odd opener "FinPulseAI covers all of the companies"; one "FotPulseAI" typo | Fixed in the chat prompt and re-scored | Prompt v5 (Dec 1) fixed a related one: no more "Reuters-style outlets aren't in this feed" |
| [x] | Cards weigh recent news (Dec 1, prompts: system v4, bull and bear v2, judge v4) | News events appear on the card with links; chatter doesn't | Shareena · a real event (lawsuit, investigation, export rule, recall, big contract, layoffs, leader leaving) must be a Bear or Bull point citing its N item; analyst picks, valuations and price moves are left out. The rating is decided from the figures first; news can only make it more cautious. 18 of 20 cards cite news (Coca-Cola and Wayfair had only chatter); every card also lists all the news it read. Ratings: 10 healthy, 8 watch, 2 at risk. The Verifier now checks ranges from news ("$15.0-$16.0 billion": both ends) and years quoted as figures. All 20 cards remade for $0.60 |
| [x] | Known borderline case: Carvana | The golden fact and the card agree | Carvana was rated healthy by a 3–2 vote on Nov 30; the golden fact says watch or at risk because of its debt ($5.18B against $3.05B of cash). Since the Dec 1 prompts it is rated watch (5 of 5), and golden facts are 20/20 |
| [ ] | Regression check from the Debate-or-Vote experiment: the 120 exact-answer questions (`presentation/questions*.json`), one tool-grounded agent each | Stays at 100%; a drop flags a data, tool or prompt bug. ~$0.40 per run | |

## Phase 6: Backend and frontend

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [x] | FastAPI: `GET /companies`, `POST /analyze/{ticker}`, `POST /chat`, `GET /health` | Endpoints tested | Shareena · `src/api/main.py`, Nov 30: token sign-in (`/auth/token`, `/me`), `/companies`, `/verdicts/{ticker}` (saved card + rating history), `/prices/{ticker}`, `/chat`, `/transcribe`, `/admin/users`; same spend cap; errors hide internals; docs at `/docs`. The Streamlit app is now a frontend that only calls the API and holds no keys |
| [x] | Cache verdicts in Snowflake (`FINPULSEAI.APP.AGENT_VERDICTS`, `src/agents/verdict_store.py`): reused while the latest filing, prompts, model and marts schema are unchanged, for at most 7 days. Written under its own role `FINPULSEAI_VERDICT_RW` (SELECT and INSERT on that table only), so the tools' role stays read-only | A repeat request returns the cached verdict: Boeing in ~7 s for $0 (vs. ~35 s, ~$0.02). Verified: the role can't update, delete, create, or read the marts or RAW | Shareena |
| [x] | Streamlit chat app (it replaces `src/view/app.py`, whose own query code connects with the admin role, not the read-only tools: retire it or move it onto `tools/warehouse.py`): chat box for questions about the 12 companies; verdict cards (rating, confidence, Bull and Bear, metrics, price chart) render inside the chat; citations are clickable | Works for all 12 tickers; a health question shows a card, other questions show cited text | Shareena · `src/view/chat_app.py`, tested with AppTest. `app.py` (Nithya's warehouse viewer) stays a local developer tool on the admin role and is never deployed |
| [x] | 🎤 Voice prompt (optional, cut first): transcribe with Gradium speech-to-text from the server (key in `.env` as `GRADIUM_API_KEY`, never in the browser), show the transcript for editing before it is sent | A spoken question is transcribed and answered; nothing is sent before the user confirms | Shareena · mic in the chat box (`st.chat_input(accept_audio=True)`), Gradium's REST endpoint via the standard library (`src/agents/voice.py`), the transcript goes back into the box for Enter; 60 s and 20 recordings per visit |
| [x] | Add the backend and frontend as services in `docker-compose.yml` | `docker compose up` starts the whole stack | Shareena · `api` (port 8000, secrets) and `app` (port 8501, no secrets, waits for a healthy API) |
| [x] | **Deploy to AWS EC2**: one `t3.xlarge` (16 GB, ~$0.17/hour) in us-east-2, Ubuntu 24.04, running the whole stack in Docker (Airflow, its Postgres, FastAPI, the Streamlit app) from `main` | `docker compose up` on EC2 starts everything; the chat answers a question end to end; the app reads the shared `ANALYTICS_*` schemas | Nithya (instance, Docker, repo) · Shareena (Dec 2: prod `dbt build` 153 pass, golden facts 41/41 data and 20/20 ratings on prod, 20 prod cards for $0.49, `data/` owned by the container user, missing API keys copied over SSH). Steps in docs/setup.md |
| [x] | Lock down the server: only the chat app is public, over HTTPS (Caddy + a free `<ip>.sslip.io` hostname). Airflow's UI (8080) is closed to the internet and reached by SSH tunnel, with the default login changed. Secrets (`.env`, the Snowflake key) are copied to the server with `chmod 600`, never into git or an image | A port scan from outside shows only 22 (SSH, limited to our IPs) and 443 | Shareena · Dec 2: live at https://3-13-187-212.sslip.io (Caddy, Let's Encrypt). API, app and Airflow bind to 127.0.0.1; from outside, 8000 and 8080 don't answer. Accounts: invite-only, one admin |
| [x] | Invite-only access: an access code (`APP_ACCESS_CODE` in `.env`) shared with the professor and class, plus a daily Claude spending cap in the app (e.g. $1/day; past it, only saved verdicts are shown) and the Anthropic console limit | Without the code nobody can ask a question; past the cap no new LLM calls are made | Shareena · `src/agents/guard.py`: closed without a code, 5 tries per session, $1/day cap across visitors. Since Nov 20: username and password accounts (`src/agents/users.py`, scrypt), a signed 12-hour pass, Sign out, and an admin-only Manage users screen. Nov 30: the access code was removed; sign-in goes through the API (`/auth/token`, 5 failed tries per 10 minutes) |
| [x] | Demo-day routine: start the instance before class, check the morning DAG run is green, stop it afterwards (it only costs while running) | A written checklist | Shareena · docs/demo.md (Dec 2), linked from the README |

## Phase 7: Production hardening (last)

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [x] | DAG schedule (parked on purpose until now), e.g. weekdays after market close (6pm ET). Turned on on the EC2 server; ~15 Tavily credits and a little Snowflake credit per run (trial: $388 of $400 left, ends ~2027-02-19) | Runs on its own; failures are visible | Shareena · `PIPELINE_SCHEDULE` in `.env` (blank = manual on laptops; the server sets `30 22 * * 1-5`) |
| [x] | Least-privilege Snowflake role for the pipeline: `FINPULSEAI_PIPELINE` owns only RAW and ANALYTICS_*, reads APP; the service user loses ACCOUNTADMIN (`src/load/create_pipeline_role.sql`) | `dbt build --target prod` and the loader work under the role; ACCOUNTADMIN only on a person's own login | Shareena · Dec 2: prod build 153 pass under the role; it can write RAW, can't create a database; the app still reads the marts |
| [x] | Golden-facts card checks read only cards built from the schema being checked (cards are saved per marts schema) | A dev card can't pass a prod check | Shareena · Dec 2 |
| [x] | Elastic IP for the server, so its address (and the sslip.io name) survives a stop and start | The site keeps one address | Nithya · Dec 2: 3.13.187.212 (`finpulse-demo`) |
| [ ] | Share-count and market-cap cross-checks in `validation.py` | Implemented, or explicitly descoped with a reason | |
| [ ] | CI with GitHub Actions: `pytest` + `dbt parse` on every PR (no production credentials) | Checks are required before a PR can merge | Shareena · unit tests on every PR (`.github/workflows/tests.yml`); `dbt parse` and required checks still to add |
| [ ] | Load the CSVs with identifiers and text kept as text (code review, 2026-11-11): `pd.read_csv` type inference turns zero-padded CIKs into numbers (staging pads them back with `lpad`) and a news title that is literally "N/A" into NULL. Needs a one-time migration: CIK is part of `RAW_XBRL_FACTS`' merge key, so changing its format would otherwise duplicate rows | No `lpad` workaround in staging; a re-run adds no rows | |
| [ ] | dbt honours `SNOWFLAKE_PRIVATE_KEY_PASSPHRASE` like the loader does, so an encrypted key works end to end (only matters if we encrypt the key) | `dbt build` works with an encrypted key | |
| [x] | Final architecture diagram, docs pass, and demo script | Someone new can follow the docs and run the project end to end | Diagram and docs pass done Nov 30 (README rebuild steps, setup, data notes); demo script and likely questions in docs/demo.md (Dec 2) |
