# FinPulseAI

**Plain-English financial health of US public companies, from their SEC filings, with every number checked.**

[![tests](https://github.com/groupnumber1/FinPulseAI/actions/workflows/tests.yml/badge.svg)](https://github.com/groupnumber1/FinPulseAI/actions/workflows/tests.yml)

The facts that show whether a company is financially sound are buried in 10-K and 10-Q filings that most beginner investors and business students never read. FinPulseAI lets them ask in plain English, typed or spoken ("Is Boeing financially healthy?"), and answers with a **verdict card**: a rating (Healthy, Watch or At risk), its confidence, the evidence for and against, and a link to the filing behind every figure. Before anything is shown, code checks each number against the source data. It explains; it does not give investment advice.

## Features

- **Verdict cards** from a multi-agent pipeline: a bull and a bear case, a judge sampled five times and majority-voted, and a verifier in code.
- **Chat with citations** over 12 companies: figures, trends, comparisons, 10-K risk factors and recent news. Every number and link in an answer must match a tool result.
- **Voice questions**: the mic in the chat box transcribes on the server (Gradium), and you check the text before sending.
- **Fresh, tested data**: an Airflow pipeline loads SEC EDGAR, Yahoo Finance and Tavily news into Snowflake, and dbt builds a tested star schema.
- **Safe to share**: username and password accounts, an admin user screen, a daily spending cap, and read-only database access for the AI.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        SEC[SEC EDGAR<br/>XBRL facts, 10-K risk text]
        YF[Yahoo Finance<br/>daily prices]
        TV[Tavily<br/>recent news]
    end
    subgraph Pipeline["Airflow"]
        EX[extract] --> VAL[validate] --> LOAD[load] --> DBT[dbt build]
    end
    subgraph Warehouse["Snowflake"]
        MARTS[(star-schema marts<br/>+ risk passages as vectors)]
    end
    subgraph Agents["Claude agents"]
        CHAT[Chat agent] -- "is X healthy?" --> VP[Verdict pipeline<br/>Research → Bull + Bear → Judge ×5 → Verifier]
    end
    SEC & YF & TV --> EX
    DBT --> MARTS
    MARTS -- "read-only tools (also over MCP)" --> CHAT & VP
    CHAT --> APP[Streamlit chat app<br/>cards, sources, voice]
```

1. **Pipeline:** Airflow pulls five years of filings and XBRL facts, 10-K risk-factor text, daily prices and news, validates them and merges them into Snowflake.
2. **Warehouse:** dbt builds staging, intermediate and mart models with 120+ data tests. Risk-factor passages are embedded locally for retrieval (RAG).
3. **Tools:** the agents read only through six parameterized tools under a role that can only `SELECT` from the marts.
4. **Agents:** a LangGraph pipeline produces each verdict, and a code verifier rejects any card whose numbers don't match the evidence. Verified cards are saved in Snowflake and reused for free.

## Tech stack

| Layer | Tools |
|---|---|
| Data pipeline | Apache Airflow, Python, SEC EDGAR API, yfinance, Tavily |
| Warehouse | Snowflake, dbt (Kimball star schema), fastembed vectors |
| AI | Claude (Haiku 5.5) via the Anthropic SDK, LangGraph, MCP, Gradium speech-to-text |
| App | Streamlit, Altair |
| Quality and ops | unittest, dbt tests, GitHub Actions, LangSmith tracing, Docker Compose |

## Results

| Check | Result |
|---|---|
| Golden facts: 37 figures and ratings copied by hand from the SEC filings | 25/25 data facts, 12/12 ratings, 106/106 claims grounded in evidence |
| Risk-factor retrieval: 11 questions with known answers | 11/11 at rank 1 |
| Unit tests (Snowflake, Claude and APIs mocked) | 140+ pass on every pull request |
| Cost | ~$0.02 per new verdict card, ~$0.002 per chat question |

The design follows an experiment in this repo: agents grounded in tools answered 120 of 120 test questions correctly, against 72% from memory, while debate rounds added cost without accuracy (Choi et al., *Debate or Vote*, NeurIPS 2025).

## Quick start

Needs Docker, [uv](https://docs.astral.sh/uv/), a Snowflake account and an Anthropic API key. The full guide, including Snowflake roles and keys, is in **[docs/setup.md](docs/setup.md)**.

```bash
git clone https://github.com/groupnumber1/FinPulseAI.git && cd FinPulseAI
uv sync && cp .env.example .env                                  # fill in .env
docker compose up --build -d                                     # Airflow at :8080; run the DAG once
uv run --env-file .env python src/agents/users.py add <username> # first account
uv run --env-file .env streamlit run src/view/chat_app.py        # the app at :8501
```

Tests: `uv run python -m unittest discover tests` (no credentials needed).

## Repository

```
src/dags      Airflow DAG            src/agents   verdict pipeline, chat agent, prompts
src/extract   data sources           src/tools    read-only warehouse tools + MCP server
src/load      Snowflake loader, SQL  src/view     Streamlit chat app and verdict lab
dbt/          warehouse models       evals/       golden facts, retrieval and chat test sets
tests/        unit tests             docs/        setup, design notes, roadmap
```

More: [project walkthrough](docs/project_walkthrough.md) · [data model](docs/dimensional_model.md) · [tool choices](docs/tool_choices.md) · [roadmap](docs/roadmap.md)

## Team

Mycline Shareena · Nithya Sarvepalli · Anusha

*Educational project. FinPulseAI explains financial data; it is not investment advice.*
