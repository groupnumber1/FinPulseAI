# FinPulseAI

FinPulseAI explains the financial health of public companies in plain English, from their SEC filings. Ask "Is Boeing healthy?" and it returns a verdict card: a rating, the evidence for and against, how confident it is, and a link to the filing behind every number. Each number on the card is checked in code against the source data before the card is shown.

**Who it's for:** beginner investors and business students who want to understand whether a company is financially sound without reading a 200-page annual report. It explains; it does not give investment advice.

**Status:** the data pipeline, warehouse, agent tools and verdict pipeline run end to end for 12 companies. The chat app (typed or spoken questions, sign-in with accounts) runs locally and in Docker; deployment is next ([roadmap](docs/roadmap.md)).

---

## How it works

```mermaid
flowchart LR
    subgraph Sources
        SEC[SEC EDGAR<br/>filings, XBRL facts, 10-K risk factors]
        YF[Yahoo Finance<br/>daily prices]
        TV[Tavily<br/>recent news]
    end
    subgraph Pipeline["Airflow DAG"]
        EX[extract] --> VAL[validate] --> LOAD[load: MERGE] --> DBT[dbt build]
    end
    subgraph Warehouse["Snowflake"]
        RAW[(RAW tables)] --> MARTS[(star-schema marts<br/>+ risk passages as vectors)]
    end
    subgraph Agents["Verdict pipeline (LangGraph)"]
        R[Research<br/>code] --> B[Bull] & BE[Bear] --> J[Judge ×5<br/>majority vote] --> V[Verifier<br/>code]
    end
    SEC & YF & TV --> EX
    LOAD --> RAW
    DBT --> MARTS
    MARTS -- "6 read-only tools (also over MCP)" --> R
    V --> CARD[Verdict card]
```

1. **Pipeline** ([src/dags](src/dags/finpulseai_ingestion.py)): Airflow pulls 5 years of 10-K/10-Q filings and XBRL financial facts from SEC EDGAR, the Item 1A risk-factor text of each 10-K, daily prices from Yahoo Finance, and recent news from Tavily. It validates everything and MERGEs it into Snowflake, so re-runs never duplicate rows.
2. **Warehouse** ([dbt/](dbt/README.md)): dbt builds a tested Kimball star schema: staging, intermediate and marts, with 120+ data tests. Risk-factor text is split into passages and embedded locally (`BAAI/bge-small-en-v1.5`), and similarity search runs in Snowflake.
3. **Tools** ([src/tools](src/tools/warehouse.py)): the agents read the warehouse only through six read-only, parameterized tools: company snapshot, financial history, prices, risk-factor search, news, company list. They run under a Snowflake role with SELECT on the marts only, and are also served over MCP.
4. **Verdict pipeline** ([src/agents](src/agents/graph.py)):
   - Research (plain code) gathers a cited evidence bundle.
   - Bull and Bear agents each argue one side.
   - A Judge is sampled five times; the majority rating wins, and confidence is the agreement rate.
   - A Verifier (plain code) checks every number on the card against the evidence. A card that fails goes back to the Judge, at most twice, then the run fails instead of showing a wrong number.

   The design follows an experiment in this repo: agents grounded in tools answered 100% of 120 test questions correctly, against 72% from memory, while debate rounds added cost without accuracy (Choi et al., *Debate or Vote*, NeurIPS 2025).

---

## Getting started

### Prerequisites

| | Needed for |
|---|---|
| [Docker Desktop](https://www.docker.com/) with ≥ 6 GB memory | Airflow (the pipeline) |
| [uv](https://docs.astral.sh/uv/) (`brew install uv`) | Python environment, dbt, tests, the apps |
| A [Snowflake](https://signup.snowflake.com/) account (a trial works) | The warehouse |
| An [Anthropic API key](https://platform.claude.com/) | The verdict pipeline (Claude Haiku 5.5, ~$0.02 per company) |
| A [Tavily API key](https://app.tavily.com/) (free tier) | Optional: news. Without it, news is skipped |

### 1. Install and configure

```bash
git clone https://github.com/groupnumber1/FinPulseAI.git && cd FinPulseAI
uv sync
cp .env.example .env
```

`.env` holds every setting and secret; it is gitignored. Fill it in as you go through the steps below. Quote values that contain spaces.

| Variable | Value |
|---|---|
| `SEC_EDGAR_USER_AGENT` | `"FinPulseAI you@example.com"`. SEC blocks requests without contact info |
| `SNOWFLAKE_*` | See step 2 |
| `SNOWFLAKE_ANALYTICS_SCHEMA` | `ANALYTICS_<YOURNAME>`: your personal dbt schemas (step 4) |
| `SNOWFLAKE_APP_ROLE` | `FINPULSEAI_APP_RO`: the read-only role the tools require (step 2) |
| `SNOWFLAKE_VERDICT_ROLE` | `FINPULSEAI_VERDICT_RW`: saves and reuses verdict cards (step 2). Optional |
| `ANTHROPIC_API_KEY` | Your Claude API key |
| `TAVILY_API_KEY` | Optional |
| `APP_ACCESS_CODE` | The shared code the chat app asks for until the first account exists (step 6). Without accounts or a code, the app stays closed |
| `APP_SESSION_SECRET` | Signs the 12-hour "stay signed in" pass. Any long random string (the command is in `.env.example`) |
| `APP_ADMINS` | Usernames that can add and remove accounts from the app, e.g. `shareena` |
| `GRADIUM_API_KEY` | Optional: Gradium speech-to-text for voice questions. Empty = no mic |
| `APP_DAILY_BUDGET_USD` | The chat app's Claude spend per day, all visitors together (default 1.00) |
| `PIPELINE_SCHEDULE` | Leave blank locally (manual runs). The server uses `30 22 * * 1-5` |
| `AIRFLOW_POSTGRES_USER`, `AIRFLOW_POSTGRES_PASSWORD` | Any values; Airflow's local metadata database |

### 2. Set up Snowflake

FinPulseAI connects with **key-pair authentication**. Some trial accounts created through Google sign-up silently reject passwords, and key pairs are the standard for service access anyway.

1. **Create the database, warehouse and raw tables** in a Snowflake worksheet:
   ```sql
   CREATE DATABASE IF NOT EXISTS FINPULSEAI;
   CREATE WAREHOUSE IF NOT EXISTS FINPULSEAI_WH WITH WAREHOUSE_SIZE = 'XSMALL' AUTO_SUSPEND = 60 AUTO_RESUME = TRUE;
   ```
   Then run [src/load/create_raw_tables.sql](src/load/create_raw_tables.sql) with `FINPULSEAI` as the active database.
2. **Generate a key pair** at the repo root (the private key is gitignored and never leaves your machine):
   ```bash
   openssl genrsa -out snowflake_rsa_key.pem 2048
   openssl pkcs8 -topk8 -inform PEM -outform PEM -in snowflake_rsa_key.pem -out snowflake_rsa_key.p8 -nocrypt
   openssl rsa -in snowflake_rsa_key.pem -pubout -out snowflake_rsa_key.pub && rm snowflake_rsa_key.pem
   ```
3. **Create a service user** and register the public key. The output of `grep -v -- "-----" snowflake_rsa_key.pub | tr -d '\n'` goes in place of `<public key>`:
   ```sql
   CREATE USER IF NOT EXISTS FINPULSEAI_SVC TYPE = SERVICE
     DEFAULT_ROLE = ACCOUNTADMIN DEFAULT_WAREHOUSE = FINPULSEAI_WH;
   GRANT ROLE ACCOUNTADMIN TO USER FINPULSEAI_SVC;
   ALTER USER FINPULSEAI_SVC SET RSA_PUBLIC_KEY='<public key>';
   DESC USER FINPULSEAI_SVC;   -- HAS_KEYPAIR must be true
   ```
4. **Create the read-only role** for the agent tools: run [src/load/create_app_role.sql](src/load/create_app_role.sql) as `ACCOUNTADMIN`, adding a grant block for your personal schemas. Then run [src/load/create_verdict_store.sql](src/load/create_verdict_store.sql): the table of saved verdicts and a role that can only read and add rows to it.
5. **Fill in `.env`:**
   ```
   SNOWFLAKE_ACCOUNT=<ORGNAME-ACCOUNTNAME>        # Snowflake > Account details
   SNOWFLAKE_USER=FINPULSEAI_SVC
   SNOWFLAKE_PRIVATE_KEY_PATH=/absolute/path/to/FinPulseAI/snowflake_rsa_key.p8
   SNOWFLAKE_ROLE=ACCOUNTADMIN
   SNOWFLAKE_WAREHOUSE=FINPULSEAI_WH
   SNOWFLAKE_DATABASE=FINPULSEAI
   SNOWFLAKE_APP_ROLE=FINPULSEAI_APP_RO
   SNOWFLAKE_VERDICT_ROLE=FINPULSEAI_VERDICT_RW
   ```
   Inside the Airflow container, `docker-compose.yml` mounts the key and overrides the path, so keep the key at the repo root.

### 3. Run the pipeline

```bash
docker compose up --build -d          # Airflow UI: http://localhost:8080 (airflow / airflow)
```

In the UI, unpause `finpulseai_ingestion` and trigger it. **Test with one company first** by setting the `tickers` parameter to `["AAPL"]`; the default runs every company. From the command line:

```bash
docker compose exec airflow airflow dags trigger finpulseai_ingestion --conf '{"tickers": ["AAPL"]}'
```

A full run takes 15–20 minutes. The last task runs dbt, so the warehouse is rebuilt automatically. **After changing `.env`, recreate the container with `docker compose up -d --force-recreate airflow`.** `docker compose restart` keeps the old environment.

### 4. Build the warehouse with dbt

The DAG runs dbt for you; run it by hand while developing models:

```bash
cd dbt
uv run --env-file ../.env dbt deps     # first time only
uv run --env-file ../.env dbt build    # seeds, models and tests, in dependency order
```

Each developer builds into their own schemas (`ANALYTICS_<YOURNAME>_STAGING`, `_INTERMEDIATE`, `_MARTS`, `_SEEDS`). The shared `ANALYTICS_*` schemas are production, built only from `main` with `dbt build --target prod`. See [dbt/README.md](dbt/README.md).

### 5. Run the verdict pipeline

```bash
# Free: print the evidence bundle the agents would see (warehouse reads only)
uv run --env-file .env python src/agents/run.py BA --evidence-only

# Full run: ~35 s and ~$0.02, capped per run by AGENT_RUN_BUDGET_USD (default $0.25)
uv run --env-file .env python src/agents/run.py BA

# Ignore a saved verdict and run again
uv run --env-file .env python src/agents/run.py BA --refresh
```

Each run prints its steps as they finish, then the verdict card, and saves a record (verdict, every LLM call's tokens, cost and latency, prompt versions) to `data/runs/`.

**Saved verdicts:** verified cards are also saved in Snowflake (`FINPULSEAI.APP.AGENT_VERDICTS`), and a repeat request returns the saved card in seconds for $0. A saved card is reused only while the company's latest filing, the prompts, the model and the marts schema are unchanged, and for at most 7 days, because the news and prices in it age.

**Verdict lab:** a Streamlit page that shows each step of a run: evidence, both cases, the five Judge votes, the number check, the card, and cost. It also replays saved runs for free.

```bash
uv run --env-file .env streamlit run src/view/verdict_lab.py
```

### 6. Chat with it

```bash
# In the terminal (~$0.003-0.01 per answer; a saved verdict card is free)
uv run --env-file .env python src/agents/chat_cli.py

# The chat app: http://localhost:8501
uv run --env-file .env streamlit run src/view/chat_app.py

# Accounts (invite only; the first one, then the rest from the app's "Manage users")
uv run --env-file .env python src/agents/users.py add <username>    # asks for the password
```

One Claude agent answers with the warehouse tools and cites its sources; "is X healthy?" shows the verdict card in the chat. Before an answer is shown, code checks that every number and link in it came from a tool result. The agent rewrites once if not, and anything still unmatched is flagged on screen. It covers only the companies in the registry, gives no buy/sell advice and makes no price predictions.

Questions can be typed or spoken: with `GRADIUM_API_KEY` set, the chat box has a mic. The recording is transcribed on the server (Gradium, ~3 free credits a second) and put back in the box to check and edit; nothing reaches Claude before you press Enter.

The app is invite-only and capped. People sign in with a username and password (scrypt-hashed in `data/users.json`) and stay signed in for 12 hours; admins (`APP_ADMINS`) add and remove accounts from the app. Before the first account exists, the shared `APP_ACCESS_CODE` is asked for instead. Past `APP_DAILY_BUDGET_USD` (default $1/day, all visitors together) it stops making LLM calls and shows saved verdict cards only.

To run the app in Docker with the rest of the stack: `docker compose up -d --build app`.

### 7. Use the tools from an MCP client (optional)

```json
{ "mcpServers": { "finpulseai-warehouse": {
    "command": "uv", "args": ["run", "--env-file", ".env", "python", "src/tools/mcp_server.py"],
    "cwd": "/absolute/path/to/FinPulseAI" } } }
```

---

## Adding a company

Every company is one row in [dbt/seeds/company_reference.csv](dbt/seeds/company_reference.csv). The pipeline, dbt, the tools and the apps all read the list from there.

1. **Add a row** with `ticker`, `display_name` (the name headlines use, e.g. `Nvidia`) and the GICS `sector`. Fill in the optional `news_*` columns only for names that are common words:
   - `news_query` adds context to the first news search ("Target retailer");
   - `news_quoted_name` is the name the backup searches put in quotes;
   - `headline_names` lists the names a headline may use ("Disney" for Walt Disney);
   - `news_exclude` drops headlines that use the name for something else ("price target").
2. **Run the tests:** `uv run python -m unittest discover tests`. A duplicate ticker, a missing field or a broken pattern fails here.
3. **Load it:** trigger the DAG with `{"tickers": ["NVDA"]}`. The SEC CIK is looked up automatically.
4. **Check the run's validation warnings.** Companies tag XBRL differently, so a missing or mistagged concept may need a row in `dbt/seeds/standard_metric_map.csv` or `xbrl_fact_exclusions.csv`.

Restart the Streamlit apps and the MCP server afterwards; they read the list when they start.

---

## Testing

| What | Command | Needs |
|---|---|---|
| Unit tests (~145): tools, news, registry, agents, verifier, voting, spend caps, chat, answer check, the chat page, voice, accounts and sign-in, golden facts | `uv run python -m unittest discover tests` | Nothing: Snowflake, LLMs and APIs are mocked. Run on every PR by GitHub Actions |
| Warehouse tests (120+) | `cd dbt && uv run --env-file ../.env dbt build` | Snowflake |
| Retrieval check: 11 questions with known answers | `uv run --env-file .env python evals/retrieval_eval.py` | Snowflake |
| Golden facts: 37 facts copied from the SEC filings (revenue, profit, acceptable rating) checked against the warehouse and the saved cards. Latest: 25/25 data, 23/23 card facts, 12/12 ratings, 107/107 grounded points | `uv run --env-file .env python evals/run_golden_facts.py` | Snowflake (free: no LLM calls) |
| Chat test set: 60 questions (facts, trends, comparisons, risks, news, refusals) | `uv run --env-file .env python evals/run_chat_eval.py --yes` (without `--yes`: a free dry run) | Snowflake, Claude (~$0.30) |

---

## Costs and safety

- **Claude:** about $0.02 and 35 s per verdict with Claude Haiku 5.5. Every run has a spending cap; parallel calls reserve their cost before they start. Set a spend limit in the Anthropic console, and keep auto-reload off.
- **Tavily:** 12–20 credits per daily run (1 per company, plus backup searches only when needed).
- **Snowflake:** an X-Small warehouse that suspends after 60 s. A full development cycle has used about $12 of trial credit.
- **The chat app:** sign-in with accounts (or an access code), a daily spend cap for all visitors together, a $0.05 cap per question, and at most 20 voice recordings per visit.
- **Least privilege:** the agent tools refuse to run without the read-only role, saved verdicts are written by a role that can only add rows to one table, and the model can never run arbitrary SQL (inputs are validated, values are bind parameters).
- **Secrets** live only in `.env` and `snowflake_rsa_key.p8`, both gitignored. Never commit them or paste them into issues or chat.

---

## Repository layout

```
├── src/
│   ├── dags/          Airflow DAG: extract → validate → load → dbt
│   ├── extract/       SEC EDGAR, Yahoo Finance, Tavily news, company registry, risk passages
│   ├── validate/      schema, coverage and freshness checks
│   ├── load/          Snowflake MERGE loader, RAW table and read-only role SQL
│   ├── tools/         read-only warehouse tools + MCP server
│   ├── agents/        verdict pipeline (research, graph, verifier), chat agent, saved verdicts, app limits, prompts/
│   └── view/          Streamlit: chat_app.py (the product), verdict_lab.py, app.py (developer warehouse viewer, admin role: never deploy)
├── dbt/               staging → intermediate → marts, seeds (incl. the company registry), tests
├── tests/             unit tests (no credentials needed)
├── evals/             retrieval check, golden facts, chat test set and scorers
├── docs/              design docs and roadmap
├── Dockerfile (Airflow), Dockerfile.app (chat app), docker-compose.yml
├── .github/workflows/ unit tests on every PR
└── pyproject.toml, uv.lock
```

---

## Contributing

- Branch from `main`, one branch per piece of work. Merge by pull request, reviewed by a teammate.
- Tests pass and the relevant doc is updated in the same PR.
- Build dbt into your own schemas; never into the shared `ANALYTICS_*` ones from a branch.
- Prompts are versioned files in `src/agents/prompts/`. Change the `version` line when you change a prompt, so run records show which version produced a verdict.

## Documentation

| Doc | What's in it |
|---|---|
| [docs/project_walkthrough.md](docs/project_walkthrough.md) | The whole pipeline, for newcomers |
| [docs/dimensional_model.md](docs/dimensional_model.md) | Star-schema design and the agent data contract |
| [dbt/README.md](dbt/README.md), [docs/dbt_deep_dive.md](docs/dbt_deep_dive.md) | The warehouse layer, file by file |
| [docs/data_notes.md](docs/data_notes.md) | Quirks of SEC XBRL and price data |
| [docs/tool_choices.md](docs/tool_choices.md) | Why each tool, and what we considered instead |
| [docs/roadmap.md](docs/roadmap.md) | Plan, decisions and remaining work |

## Known limitations

- **12 companies.** Adding one is a row in the registry plus a DAG run.
- **Intel has no risk-factor text:** its 10-K layout doesn't match the Item 1A parser.
- **Data is as fresh as the last DAG run.** Prices end at the last complete trading day; filings arrive quarterly.
- **News is context, not fact.** Figures on a verdict card are checked against filings; news is quoted and attributed.
- **Not investment advice.**
