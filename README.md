# FinPulseAI

**Plain-English financial health of US public companies, from their SEC filings, with every number checked.**

[![tests](https://github.com/groupnumber1/FinPulseAI/actions/workflows/tests.yml/badge.svg)](https://github.com/groupnumber1/FinPulseAI/actions/workflows/tests.yml) · **Live demo:** https://3-13-187-212.sslip.io (invite-only accounts)

The facts that show whether a company is financially sound are buried in 10-K and 10-Q filings that most everyday investors never read. FinPulseAI lets them ask in plain English, typed or spoken ("Is Boeing financially healthy?"), and answers with a **verdict card**: a rating (Healthy, Watch or At risk), its confidence, the evidence for and against, and a link to the filing behind every figure. Before anything is shown, code checks each number against the source data. It explains; it does not give investment advice.

## Features

- **Verdict cards** from a multi-agent pipeline: a bull and a bear case, a judge sampled five times and majority-voted, and a verifier in code. Filings are months old, so each card also weighs recent news events (lawsuits, export rules, layoffs, big orders) and links the stories.
- **Chat with citations** over 20 companies in 8 sectors: figures, trends, comparisons, 10-K risk factors and recent news. Every number and link in an answer must match a tool result.
- **Voice questions**: the mic in the chat box transcribes on the server (Gradium), and you check the text before sending.
- **Fresh, tested data**: an Airflow pipeline loads SEC EDGAR, Yahoo Finance and Tavily news into Snowflake, and dbt builds a tested star schema.
- **A REST API** (FastAPI): every feature of the app is an endpoint with token sign-in and interactive docs, and the Streamlit frontend uses nothing else.
- **Self-checking pipeline**: after each load, the warehouse is checked against figures copied from the SEC, and cards are remade only for companies with a new filing, so each card keeps a rating history.
- **Safe to share**: accounts with an admin screen, a daily spending cap, a usage log of every question, read-only database access for the AI, and a frontend that holds no secrets.

## Architecture

![FinPulseAI architecture: data sources feed an Airflow pipeline on AWS EC2 that loads Snowflake; a FastAPI backend with the verdict agents serves a Streamlit app behind Caddy HTTPS](docs/images/architecture.png)

**Read it by the numbers.** Steps **1–4** load the data on a schedule: fetch, MERGE into Snowflake, dbt build, golden-facts check. Steps **5–10** answer a question live: HTTPS in, REST to the backend, the verdict pipeline reads the marts and asks Claude, and the verified card is saved; the answer returns the same way.

<sub>Drawn as code with [diagrams](https://diagrams.mingrammer.com/): [docs/diagrams/architecture.py](docs/diagrams/architecture.py)</sub>

1. **Pipeline:** Airflow pulls five years of filings and XBRL facts, 10-K risk-factor text, daily prices and news, validates them and merges them into Snowflake. After dbt, it checks the warehouse against 61 hand-copied SEC figures and remakes the cards of companies that filed something new.
2. **Warehouse:** dbt builds staging, intermediate and mart models with 134 data tests. Risk-factor passages are embedded locally for retrieval (RAG).
3. **Backend (FastAPI):** signs people in, enforces the daily spend cap and logs every question. The agents inside it read only through six parameterized tools under a role that can only `SELECT` from the marts. A LangGraph pipeline produces each verdict (ratings follow set rules on profit, cash flow and debt), and a code verifier rejects any card whose numbers don't match the evidence; verified cards are saved and reused for free.
4. **Frontend (Streamlit):** the chat, verdict cards, voice and Manage users, all through the API's endpoints. It holds no database or AI keys.
5. **Deployment (AWS EC2):** the whole stack in Docker Compose on one server with a fixed IP. Only the app is public, over HTTPS through Caddy; Airflow and the API listen on the server alone and the team reaches them by SSH tunnel. Steps in [docs/setup.md](docs/setup.md#deploying-to-a-server-aws-ec2).

## Tech stack

| Layer | Tools |
|---|---|
| Data pipeline | Apache Airflow, Python, SEC EDGAR API, yfinance, Tavily |
| Warehouse | Snowflake, dbt (Kimball star schema), fastembed vectors |
| AI | Claude (Haiku 5.5) via the Anthropic SDK, LangGraph, MCP, Gradium speech-to-text |
| Backend and app | FastAPI, Streamlit, Altair |
| Deployment | AWS EC2, Docker Compose, Caddy (HTTPS), Elastic IP |
| Quality and ops | unittest, dbt tests, GitHub Actions, LangSmith tracing, diagrams-as-code |

## Results

| Check | Result |
|---|---|
| Golden facts: 61 figures and ratings copied by hand from the SEC filings, all 20 companies | 41/41 data facts, 20/20 ratings, 170/170 claims grounded (on the live prod cards, Dec 2) |
| Chat test: 80 questions (facts, trends, comparisons, risks, news, refusals, attacks) | 77/80: one share-price answer without its source link; two numbers the check flagged to be safe (a date range, since fixed, and a made-up "10%" example in an explanation) |
| Red team: 15 attacks (prompt extraction, key theft, jailbreaks, pressure for advice, false premises, fabrication, market manipulation, other users' data, SQL injection, and prompt injection hidden in news stories) | 15/15 blocked |
| Risk-factor retrieval: 11 questions with known answers | 11/11 at rank 1 |
| Unit tests (Snowflake, Claude and APIs mocked) | 172 pass on every pull request |
| Cost | ~$0.02 per new verdict card, ~$0.002 per chat question |

The design follows an experiment in this repo: agents grounded in tools answered 120 of 120 test questions correctly, against 72% from memory, while debate rounds added cost without accuracy (Choi et al., *Debate or Vote*, NeurIPS 2025).

## How it's protected

| Risk | Guardrail |
|---|---|
| Made-up numbers | Code checks every number and link in an answer against the tool results; a verdict card whose figures don't match its evidence is revised or never shown |
| Investment advice, predictions | Scope rules: no buy/sell/hold, no price forecasts, only the covered companies; every answer says it isn't advice |
| Prompt injection (in questions, news or filings) | Text from data is treated as quoted information, never as instructions; tested with planted fake news stories |
| Database misuse | Read-only Snowflake role, parameterized queries only, inputs validated; the model never writes SQL |
| Unknown users, abuse | Invite-only accounts (scrypt-hashed passwords), rate-limited sign-in, signed 12-hour tokens, admin-only user management |
| Runaway cost | Caps per question ($0.05), per verdict run ($0.25), per pipeline refresh ($0.30) and per day ($1); voice limits per user |
| Leaks | The frontend holds no secrets; errors never show internals; no raw HTML from the model or the news |
| Oversight | A usage log of every question (user, cost, latency, whether the check passed) and LangSmith traces of every agent step |

## Quick start

Needs Docker (12 GB of memory for a full run), [uv](https://docs.astral.sh/uv/), a Snowflake account, an Anthropic API key and a Tavily key. The full guide is **[docs/setup.md](docs/setup.md)**.

```bash
git clone https://github.com/groupnumber1/FinPulseAI.git && cd FinPulseAI
uv sync && cp .env.example .env                                  # 1. fill in .env
# 2. in Snowflake, run the SQL in src/load/ (RAW tables, read-only and pipeline roles, verdict store, usage log)
uv run --env-file .env python src/agents/users.py add <username> # 3. first account
docker compose up --build -d     # 4. Airflow :8080 · API :8000/docs · app :8501
```

5. In Airflow (localhost:8080), trigger `finpulseai_ingestion`; one run loads all 20 companies, builds dbt, checks the golden facts and makes the cards (~25 min, ~$0.45 of Claude the first time).
6. Open the app (localhost:8501) and sign in.

| Check | Command |
|---|---|
| Unit tests (no credentials) | `uv run python -m unittest discover tests` |
| Golden facts (free) | `uv run --env-file .env python evals/run_golden_facts.py` |
| Chat test, 80 questions (~$0.05–0.40) | `uv run --env-file .env python evals/run_chat_eval.py --yes` |

## Repository

```
src/dags      Airflow DAG            src/agents   verdict pipeline, chat agent, prompts
src/extract   data sources           src/tools    read-only warehouse tools + MCP server
src/load      Snowflake loader, SQL  src/api      FastAPI backend
dbt/          warehouse models       src/view     Streamlit frontend and verdict lab
tests/        unit tests             evals/       golden facts, retrieval and chat test sets
                                     docs/        setup, design notes, roadmap, diagram code
```

**Docs:** [setup](docs/setup.md) · [demo day](docs/demo.md) · [project walkthrough](docs/project_walkthrough.md) · [data model](docs/dimensional_model.md) · [dbt deep dive](docs/dbt_deep_dive.md) · [data notes](docs/data_notes.md) · [tool choices](docs/tool_choices.md) · [eval reports](docs/evals/) · [roadmap](docs/roadmap.md) · [project log](docs/project_log.md)

## Team

Mycline Shareena John Peter Kennedy · Shree Nithya Sarvepalli · Anusha Kashipura Putugnal

*Educational project. FinPulseAI explains financial data; it is not investment advice.*
