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

```mermaid
flowchart TB
    subgraph SRC["① Data sources"]
        direction LR
        SEC["📄 <b>SEC EDGAR</b><br/>10-K / 10-Q filings<br/>XBRL facts · risk factors"]
        YF["📈 <b>Yahoo Finance</b><br/>daily share prices"]
        TV["📰 <b>Tavily</b><br/>news, allow-listed sites"]
        SEC ~~~ YF ~~~ TV
    end

    subgraph AF["② Airflow DAG · on a schedule or on demand · 20 companies"]
        direction LR
        EX["⚙️ <b>Extract</b><br/>SEC · prices · news"] --> VAL["<b>Validate</b><br/>schema, coverage,<br/>cross-checks"] --> LD["<b>Load</b><br/>MERGE into RAW"] --> DBT["<b>dbt build</b><br/>18 models · 134 tests"] --> GF["<b>Golden facts</b><br/>61 SEC figures;<br/>fail on drift"] --> RV["<b>Re-verdict</b><br/>only companies with<br/>a new filing"]
    end

    subgraph SF["③ Snowflake warehouse"]
        direction LR
        RAW[("<b>RAW</b><br/>filings · XBRL facts<br/>prices · news · risk text")] -->|dbt| MARTS[("<b>Marts</b> · star schema<br/>company health · financials<br/>prices · news · risk vectors")]
        SAVED[("<b>AGENT_VERDICTS</b><br/>verified cards<br/>+ rating history")]
        LOG[("<b>USAGE_LOG</b><br/>every question<br/>→ fct_usage_daily")]
        MARTS ~~~ SAVED ~~~ LOG
    end

    subgraph BE["④ FastAPI backend · token sign-in · daily spend cap"]
        direction LR
        TOOLS["🔒 <b>Read-only tools</b><br/>SELECT-only role · also MCP<br/>snapshot · history · prices<br/>risk search (RAG) · news"]
        CHAT{{"<b>Chat agent</b> · Claude Haiku 5.5<br/>picks tools, cites sources;<br/>every number and link checked"}} -->|"is X healthy?"| VP["<b>Verdict pipeline · LangGraph</b><br/>Research → Bull + Bear →<br/>Judge × 5 (vote) → Verifier"]
        STT["🎙️ <b>Speech to text</b><br/>Gradium"]
        TOOLS ~~~ CHAT
        VP ~~~ STT
    end

    subgraph UI["⑤ Streamlit frontend · no secrets"]
        direction LR
        AUTH["🔑 <b>Sign-in</b><br/>accounts · admin"]
        CARD["💬 <b>Answer + verdict card</b><br/>rating · figures · chart · history"]
        MIC["🎙️ <b>Voice</b> in the chat box"]
        AUTH ~~~ CARD ~~~ MIC
    end

    USER(("👤 Everyday<br/>investors"))
    OPS["🐳 <b>Docker Compose</b> on AWS EC2: airflow · airflow-db · api · app<br/>📊 LangSmith traces · usage log · evals (golden facts, 80 chat questions, red team)"]

    SRC --> AF --> SF -->|"marts, saved cards"| BE -->|"REST: /chat · /verdicts · /prices · /transcribe"| UI <--> USER
    UI ~~~ OPS

    classDef src fill:#F1F5F9,stroke:#64748B,color:#0F172A
    classDef air fill:#E7F2FD,stroke:#017CEE,color:#0F172A
    classDef snow fill:#E6F6FC,stroke:#29B5E8,color:#0F172A
    classDef tool fill:#FFF7E6,stroke:#D4A017,color:#0F172A
    classDef agent fill:#FBEDE6,stroke:#D97757,color:#0F172A
    classDef app fill:#FFECEC,stroke:#FF4B4B,color:#0F172A
    classDef person fill:#FFFFFF,stroke:#334155,color:#0F172A
    class SEC,YF,TV src
    class EX,VAL,LD,DBT,GF,RV air
    class RAW,MARTS,SAVED,LOG snow
    class TOOLS,STT tool
    class CHAT,VP agent
    class AUTH,CARD,MIC app
    class USER person
    class OPS src
    style SRC fill:#F8FAFC,stroke:#94A3B8,color:#0F172A
    style AF fill:#F3F8FE,stroke:#017CEE,color:#0F172A
    style SF fill:#F2FAFD,stroke:#29B5E8,color:#0F172A
    style BE fill:#FDF6F2,stroke:#009688,color:#0F172A
    style UI fill:#FFF5F5,stroke:#FF4B4B,color:#0F172A
```

1. **Pipeline:** Airflow pulls five years of filings and XBRL facts, 10-K risk-factor text, daily prices and news, validates them and merges them into Snowflake. After dbt, it checks the warehouse against 61 hand-copied SEC figures and remakes the cards of companies that filed something new.
2. **Warehouse:** dbt builds staging, intermediate and mart models with 134 data tests. Risk-factor passages are embedded locally for retrieval (RAG).
3. **Backend (FastAPI):** signs people in, enforces the daily spend cap and logs every question. The agents inside it read only through six parameterized tools under a role that can only `SELECT` from the marts. A LangGraph pipeline produces each verdict (ratings follow set rules on profit, cash flow and debt), and a code verifier rejects any card whose numbers don't match the evidence; verified cards are saved and reused for free.
4. **Frontend (Streamlit):** the chat, verdict cards, voice and Manage users, all through the API's endpoints. It holds no database or AI keys.

## Tech stack

| Layer | Tools |
|---|---|
| Data pipeline | Apache Airflow, Python, SEC EDGAR API, yfinance, Tavily |
| Warehouse | Snowflake, dbt (Kimball star schema), fastembed vectors |
| AI | Claude (Haiku 5.5) via the Anthropic SDK, LangGraph, MCP, Gradium speech-to-text |
| Backend and app | FastAPI, Streamlit, Altair |
| Quality and ops | unittest, dbt tests, GitHub Actions, LangSmith tracing, Docker Compose |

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
# 2. in Snowflake, run the SQL in src/load/ (roles, RAW tables, verdict store, usage log)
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
                                     docs/        setup, design notes, roadmap
```

**Docs:** [setup](docs/setup.md) · [demo day](docs/demo.md) · [project walkthrough](docs/project_walkthrough.md) · [data model](docs/dimensional_model.md) · [dbt deep dive](docs/dbt_deep_dive.md) · [data notes](docs/data_notes.md) · [tool choices](docs/tool_choices.md) · [eval reports](docs/evals/) · [roadmap](docs/roadmap.md)

## Team

Mycline Shareena John Peter Kennedy · Shree Nithya Sarvepalli · Anusha Kashipura Putugnal

*Educational project. FinPulseAI explains financial data; it is not investment advice.*
