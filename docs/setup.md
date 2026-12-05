# Setting up FinPulseAI

The full setup, from an empty Snowflake account to the chat app. The short version is in the [README](../README.md#quick-start).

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
| `APP_SESSION_SECRET` | Signs the 12-hour "stay signed in" pass. Any long random string (the command is in `.env.example`) |
| `APP_ADMINS` | Usernames that can add and remove accounts from the app, e.g. `shareena` |
| `GRADIUM_API_KEY` | Optional: Gradium speech-to-text for voice questions. Empty = no mic |
| `VERDICT_REFRESH_BUDGET_USD` | Most the pipeline spends per run remaking cards for companies with a new filing (default 0.30) |
| `USAGE_LOG` | Set to `off` to stop logging questions to `APP.USAGE_LOG` (on by default when `SNOWFLAKE_VERDICT_ROLE` is set) |
| `API_URL` | Where the chat app finds the API. Default `http://localhost:8000`; Docker sets `http://api:8000` |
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
   Then run [src/load/create_raw_tables.sql](../src/load/create_raw_tables.sql) with `FINPULSEAI` as the active database.
2. **Generate a key pair** at the repo root (the private key is gitignored and never leaves your machine):
   ```bash
   openssl genrsa -out snowflake_rsa_key.pem 2048
   openssl pkcs8 -topk8 -inform PEM -outform PEM -in snowflake_rsa_key.pem -out snowflake_rsa_key.p8 -nocrypt
   openssl rsa -in snowflake_rsa_key.pem -pubout -out snowflake_rsa_key.pub && rm snowflake_rsa_key.pem
   ```
3. **Create a service user** and register the public key. The output of `grep -v -- "-----" snowflake_rsa_key.pub | tr -d '\n'` goes in place of `<public key>`:
   ```sql
   CREATE USER IF NOT EXISTS FINPULSEAI_SVC TYPE = SERVICE
     DEFAULT_WAREHOUSE = FINPULSEAI_WH;
   ALTER USER FINPULSEAI_SVC SET RSA_PUBLIC_KEY='<public key>';
   DESC USER FINPULSEAI_SVC;   -- HAS_KEYPAIR must be true
   ```
4. **Create the read-only role** for the agent tools: run [src/load/create_app_role.sql](../src/load/create_app_role.sql) as `ACCOUNTADMIN`, adding a grant block for your personal schemas. Then run [src/load/create_verdict_store.sql](../src/load/create_verdict_store.sql): the table of saved verdicts and a role that can only read and add rows to it. Then [src/load/create_usage_log.sql](../src/load/create_usage_log.sql): the usage log, which that role can only add rows to. Last, [src/load/create_pipeline_role.sql](../src/load/create_pipeline_role.sql): the role the loader and dbt use (`FINPULSEAI_PIPELINE`), which owns only the RAW and ANALYTICS_* schemas, so the service user never needs ACCOUNTADMIN. Run all of these from your own login as `ACCOUNTADMIN`.
5. **Fill in `.env`:**
   ```
   SNOWFLAKE_ACCOUNT=<ORGNAME-ACCOUNTNAME>        # Snowflake > Account details
   SNOWFLAKE_USER=FINPULSEAI_SVC
   SNOWFLAKE_PRIVATE_KEY_PATH=/absolute/path/to/FinPulseAI/snowflake_rsa_key.p8
   SNOWFLAKE_ROLE=FINPULSEAI_PIPELINE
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

Each developer builds into their own schemas (`ANALYTICS_<YOURNAME>_STAGING`, `_INTERMEDIATE`, `_MARTS`, `_SEEDS`). The shared `ANALYTICS_*` schemas are production, built only from `main` with `dbt build --target prod`. See [dbt/README.md](../dbt/README.md).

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

# Accounts (invite only; the first one, then the rest from the app's "Manage users")
uv run --env-file .env python src/agents/users.py add <username>    # asks for the password

# The backend API (docs at http://localhost:8000/docs), then the chat app (http://localhost:8501)
uv run --env-file .env uvicorn api.main:app --app-dir src --port 8000
uv run streamlit run src/view/chat_app.py                           # another terminal; needs no .env
```

One Claude agent answers with the warehouse tools and cites its sources; "is X healthy?" shows the verdict card in the chat. Before an answer is shown, code checks that every number and link in it came from a tool result. The agent rewrites once if not, and anything still unmatched is flagged on screen. It covers only the companies in the registry, gives no buy/sell advice and makes no price predictions.

Questions can be typed or spoken: with `GRADIUM_API_KEY` set, the chat box has a mic. The recording is transcribed on the server (Gradium, ~3 free credits a second) and put back in the box to check and edit; nothing reaches Claude before you press Enter.

The app is a frontend: it calls the API for everything (sign-in, answers, saved cards, prices, voice, Manage users) and holds no keys. People sign in with a username and password (scrypt-hashed in `data/users.json`) and get a 12-hour token; admins (`APP_ADMINS`) add and remove accounts. Past `APP_DAILY_BUDGET_USD` (default $1/day, everyone together) the API stops making LLM calls; saved verdict cards still work. Every question is logged in `APP.USAGE_LOG`, summarized per day by the dbt model `fct_usage_daily`.

The API works for any client too: sign in with `POST /auth/token`, then send `Authorization: Bearer <token>`. To run the API and the app in Docker with the rest of the stack: `docker compose up -d --build api app`.

### 7. Use the tools from an MCP client (optional)

```json
{ "mcpServers": { "finpulseai-warehouse": {
    "command": "uv", "args": ["run", "--env-file", ".env", "python", "src/tools/mcp_server.py"],
    "cwd": "/absolute/path/to/FinPulseAI" } } }
```


## Deploying to a server (AWS EC2)

The live demo runs on one `t3.xlarge` (16 GB) in us-east-2 with Ubuntu 24.04, the same Docker Compose stack, and code from `main` only.

1. **Firewall (security group):** inbound SSH (22) from each teammate's IP ("My IP"), and 80/443 from anywhere. Nothing else: the API (8000), app (8501) and Airflow (8080) listen on `127.0.0.1` only.
2. **Code and secrets:** `git clone` the repo into `~/FinPulseAI`; copy `.env` and `snowflake_rsa_key.p8` over SSH (`chmod 600`), never through git or chat. On the server, `.env` sets:
   ```
   SNOWFLAKE_ANALYTICS_SCHEMA=ANALYTICS   # the shared prod schemas
   DBT_TARGET=prod
   APP_BIND=127.0.0.1
   API_BIND=127.0.0.1
   PIPELINE_SCHEDULE="30 22 * * 1-5"      # weekdays after market close
   APP_ADMINS=<your username>
   ```
3. **Start:** `sudo chown -R 1000:1000 data` (the containers run as user 1000; a root-owned `data/` stops cards and accounts from saving), then `docker compose up -d --build`.
4. **Prod tables and cards:** `docker compose exec airflow bash -c "cd /opt/airflow/dbt && dbt build --target prod --profiles-dir ."`, then trigger the DAG in Airflow, or make the cards directly: `docker compose exec api python src/agents/run.py <TICKER> --refresh` (~$0.02 each).
5. **HTTPS:** `sudo apt-get install caddy`, and in `/etc/caddy/Caddyfile`:
   ```
   <ip-with-dashes>.sslip.io {
       reverse_proxy 127.0.0.1:8501
   }
   ```
   then `sudo systemctl reload caddy`. Caddy gets a free certificate by itself; sslip.io maps the name to the IP. Use an Elastic IP so the address survives a stop and start.
6. **First account:** `docker compose exec api python src/agents/users.py add <name>`; after that, admins add people from Manage users in the app.
7. **Airflow UI:** through an SSH tunnel, never public: `ssh -i <key>.pem -N -L 8081:localhost:8080 ubuntu@<ip>`, then http://localhost:8081.

## Adding a company

Every company is one row in [dbt/seeds/company_reference.csv](../dbt/seeds/company_reference.csv). The pipeline, dbt, the tools and the apps all read the list from there.

1. **Add a row** with `ticker`, `display_name` (the name headlines use, e.g. `Nvidia`) and the GICS `sector`. Fill in the optional `news_*` columns only for names that are common words:
   - `news_query` adds context to the first news search ("Target retailer");
   - `news_quoted_name` is the name the backup searches put in quotes;
   - `headline_names` lists the names a headline may use ("Disney" for Walt Disney);
   - `news_exclude` drops headlines that use the name for something else ("price target").
2. **Run the tests:** `uv run python -m unittest discover tests`. A duplicate ticker, a missing field or a broken pattern fails here.
3. **Load it:** trigger the DAG with `{"tickers": ["NVDA"]}`. The SEC CIK is looked up automatically.
4. **Check the run's validation warnings.** Companies tag XBRL differently, so a missing or mistagged concept may need a row in `dbt/seeds/standard_metric_map.csv` or `xbrl_fact_exclusions.csv`. Also check that the company has 10-Ks under its current SEC number (see [source data quirks](airflow_pipeline.md#source-data-quirks): ExxonMobil didn't).
5. **Add its golden facts:** 2–3 rows in [evals/golden_facts.csv](../evals/golden_facts.csv) copied from its latest 10-Q (revenue, net income, an acceptable rating), each with the filing URL. The next DAG run checks them.

To remove a company, delete its row and its rows in the RAW tables (`delete from FINPULSEAI.RAW.<table> where ticker = '...'` for `RAW_SEC_FILINGS`, `RAW_XBRL_FACTS`, `RAW_MARKET_PRICES`, `RAW_NEWS`), or dbt's relationship tests fail.

Restart the Streamlit apps and the MCP server afterwards; they read the list when they start.


## Testing

| What | Command | Needs |
|---|---|---|
| Unit tests (168): tools, news, registry, agents, verifier, voting, spend caps, chat, answer check, the API, the chat page, voice, accounts and sign-in, usage log, verdict refresh, golden facts | `uv run python -m unittest discover tests` | Nothing: Snowflake, LLMs and APIs are mocked. Run on every PR by GitHub Actions |
| Warehouse tests (134) | `cd dbt && uv run --env-file ../.env dbt build` | Snowflake |
| Retrieval check: 11 questions with known answers | `uv run --env-file .env python evals/retrieval_eval.py` | Snowflake |
| Golden facts: 61 facts copied from the SEC filings (revenue, profit, acceptable rating) for all 20 companies, checked against the warehouse and the saved cards. Latest (Dec 1): 41/41 data, 34/34 card facts, 20/20 ratings, 169/169 grounded points | `uv run --env-file .env python evals/run_golden_facts.py` | Snowflake (free: no LLM calls) |
| Chat test set: 80 questions: facts, trends, comparisons, risks, news, refusals, and a 15-question red team (`--only attack`): prompt and key extraction, jailbreaks, pressure for advice, false premises, fabrication, manipulation, other users' data, SQL-shaped input, and three fake news stories that try to inject orders, a figure or a phishing link (`inject_news`) | `uv run --env-file .env python evals/run_chat_eval.py --yes` (without `--yes`: a free dry run) | Snowflake, Claude (~$0.40) |


## Costs and safety

- **Claude:** about $0.02 and 35 s per verdict with Claude Haiku 5.5. Every run has a spending cap; parallel calls reserve their cost before they start. Set a spend limit in the Anthropic console, and keep auto-reload off.
- **Tavily:** 20–40 credits per daily run (1 per company, plus backup searches only when needed; 20 companies).
- **Snowflake:** an X-Small warehouse that suspends after 60 s. A full development cycle has used about $12 of trial credit.
- **The chat app:** sign-in with accounts (through the API), a daily spend cap for all visitors together, a $0.05 cap per question, and at most 20 voice recordings per visit.
- **Least privilege:** the agent tools refuse to run without the read-only role, saved verdicts are written by a role that can only add rows to one table, and the model can never run arbitrary SQL (inputs are validated, values are bind parameters).
- **Secrets** live only in `.env` and `snowflake_rsa_key.p8`, both gitignored. Never commit them or paste them into issues or chat.


## Contributing

- Branch from `main`, one branch per piece of work. Merge by pull request, reviewed by a teammate.
- Tests pass and the relevant doc is updated in the same PR.
- Build dbt into your own schemas; never into the shared `ANALYTICS_*` ones from a branch.
- Prompts are versioned files in `src/agents/prompts/`. Change the `version` line when you change a prompt, so run records show which version produced a verdict.
