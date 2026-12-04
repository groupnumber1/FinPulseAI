# Project log

What we built, week by week, with the decisions and problems along the way.

## Timeline

| Dates | What was done |
|---|---|
| Oct 17 | Repository created |
| Oct 23–24 | Project scaffold; first working ingestion: SEC EDGAR + yfinance into Snowflake RAW |
| Oct 26 | Kimball star schema designed for the warehouse |
| Oct 30–31 | dbt project on Snowflake (key-pair login): staging models with tests, XBRL metric map, quarterly metrics with derived Q4 and cash flow, reviewed fact exclusions, `dim_company`, `dim_date`, `fct_daily_price`, `fct_company_financials`, `fct_company_health`; first Streamlit viewer |
| Oct 31 | Star-schema marts on top of the dbt intermediate layer |
| Nov 2 | A personal dev schema per developer, shared `ANALYTICS_*` schemas for prod |
| Nov 2 | Risk factors (Item 1A) pulled from 10-Ks; Airflow runs dbt after each load |
| Nov 2 | Risk-factor models and `risk_language_delta` |
| Nov 3 | Retries for brief DAG failures; risk-factor freshness check |
| Nov 3 | Read-only warehouse tools for the agents, served over MCP; read-only Snowflake role; semantic search over risk factors |
| Nov 5–6 | Agent design revised after a Debate-or-Vote experiment; reconnect when the Snowflake session expires |
| Nov 11 | Company news from Tavily (extract, load, dbt, tool); verdict pipeline (Research → Bull/Bear → 5 Judges → Verifier) live for 12 companies; company registry; two rounds of code-review fixes; `docs/tool_choices.md` |
| Nov 16 | Verified verdicts saved in Snowflake and reused, so a card is made once, not on every visit |
| Nov 19 | Golden facts evaluation: figures copied by hand from the filings, checked against the warehouse and the cards |
| Nov 20 | Chat agent and chat app with verdict cards; app limits; unit tests on every pull request (GitHub Actions); LangSmith tracing; voice questions (Gradium); user accounts and sign-in |
| Nov 30 | FastAPI backend (Streamlit became a frontend only); pipeline gates: golden facts check, card refresh on new filings, usage log; 20 companies in 8 sectors; rating rules tied to the figures; red-team chat tests |
| Dec 1 | Verifier accepts number ranges and dates from news; cards cite important news |
| Dec 2 | AWS EC2 server launched and Elastic IP 3.13.187.212 created |
| Dec 2 | Deployed on EC2 with Docker Compose; HTTPS through Caddy; Airflow and the API reachable only by SSH tunnel; least-privilege pipeline role (ACCOUNTADMIN removed from the service user); daily schedule on weekdays; demo checklist; architecture diagram as code |
| Dec 4 | Containers restart by themselves after a server restart; scheduled run green, $0 of Claude (no new filings) |

## Key decisions

- **Snowflake + dbt star schema.** The agents read clean, tested tables, never raw API output.
- **Code checks every number.** The Verifier compares each figure on a card with the warehouse before anyone sees it; a card that fails is not shown.
- **Make cards once and reuse them.** Saved verdicts keep the Claude cost low; a card is remade only when the company files something new.
- **Dev and prod kept apart.** Each developer has their own schema; the shared prod schemas are built only from `main`.
- **Only the app is public.** Airflow and the API listen on the server alone, behind an SSH tunnel.
- **Least privilege.** Separate Snowflake roles for the pipeline, the read-only app and saving verdicts.

## Problems and how we fixed them

| Problem | Fix |
|---|---|
| Some filings tag values wrongly in XBRL | A reviewed exclusions seed in dbt, with a note for each one |
| Q4 is not reported on its own | Derived from the full year minus Q1–Q3, for income, cash flow and EPS |
| Disney's operating cash flow was missing for 4 quarters | Pulled the continuing-operations concept as well |
| A flaky news test (Python randomizes `hash()` per process) | A fixed stand-in embedding; 0 of 40 seeds fail |
| Carvana's card used quarter labels as figures and failed the number check | Remade the card; the golden facts check now runs on the live prod cards |
| The server first read a dev schema with only 12 companies | Switched to the prod `ANALYTICS` schemas and rebuilt dbt |
| Card runs failed on the server (folder permissions, missing API key) | Fixed the folder owner and copied the key over SSH |
| Two pipeline runs at once | `max_active_runs=1` in the DAG |
| Airflow stayed down after a server restart | `restart: unless-stopped` on every container |

## Results (Dec 2, live prod cards)

41/41 data facts, 20/20 ratings, 170/170 claims grounded; 172 unit tests pass. Details in [docs/evals/](evals/).
