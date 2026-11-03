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
  real Snowflake data, and the relevant doc (`project_walkthrough.md`,
  `dbt_deep_dive.md`, or this file) is updated in the same PR.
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

## Phase 0: Housekeeping before the next layer

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [x] | Full 12-ticker DAG run to load the new cash and debt concepts and the Item 1A text for every company | All 5 tasks green; RAW_RISK_FACTORS has 5 rows for each of 11 tickers (INTC is the documented gap) | Shareena |
| [x] | Re-enable source freshness for `raw_risk_factors` in `_sources.yml` | `dbt source freshness` passes on all 4 RAW tables | Shareena |
| [ ] | Open PR `Data-Engineering` → `main` and get it reviewed | Merged into `main`, tagged `v0.1-data-layer` | |
| [ ] | Build the shared schemas from `main`: `dbt build --target prod` | `ANALYTICS_MARTS` matches `main`. Right now it holds older models from before the dev/prod split | |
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
| [ ] | Skip re-embedding 10-Ks whose Item 1A text hasn't changed (compare `content_hash`). Embedding every passage adds ~5 min to each DAG run, though the text changes only once a year | A no-change run embeds 0 passages | |

## Phase 4: Agents (LangGraph)

The flow: **Research → Bull and Bear in parallel → Judge → Verifier**, and
the Verifier sends the verdict back to the Judge if it fails.

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [ ] | **Decision:** LLM provider and model, plus a spending limit (`.env` already has `LLM_PROVIDER=anthropic`, but no key yet) | Key shared out of band; limit set in the provider console | |
| [ ] | Graph state schema: ticker, evidence, bull case, bear case, verdict, citations | Typed (Pydantic/TypedDict), and the graph compiles | |
| [ ] | Research agent: gathers metrics, history, prices, and risk passages using the tools only | Produces an evidence bundle with a citation on every item | |
| [ ] | Bull and Bear agents, run in parallel on the same evidence | Each argument cites specific evidence items | |
| [ ] | Judge agent: structured verdict (health rating, confidence, reasoning) | Output validates against a Pydantic schema | |
| [ ] | Verifier: checks every number and claim in the verdict against the tool data | Rejects a verdict with a planted wrong number; retries a limited number of times, then fails loudly | |
| [ ] | Prompts kept as versioned files in the repo, not inline strings | Every prompt lives under `src/agents/prompts/` | |
| [ ] | Per-run logging: tokens, cost, latency, and which tools were called | Visible for every run | |

## Phase 5: Evaluation

This phase is what separates a demo from a project you can defend.

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [ ] | Golden set: per-company facts the verdict must get right (e.g. Intel's latest quarter has negative net income) | At least 2 facts for each of the 12 companies | |
| [ ] | Eval script: run all 12 companies and score how many claims are grounded, plus the verifier pass rate | One command produces a results table | |
| [ ] | Record the baseline scores, and re-run after every prompt change | Results saved under `docs/evals/` | |

## Phase 6: Backend and frontend

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [ ] | FastAPI: `GET /companies`, `POST /analyze/{ticker}`, `GET /health` | Endpoints tested | |
| [ ] | Cache verdicts in Snowflake (`AGENT_VERDICTS`, keyed by ticker and latest filing) so the same question doesn't pay for the LLM twice | A repeat request returns the cached verdict | |
| [ ] | Streamlit: replace the placeholder with the metrics, price chart, verdict, and clickable citations | Works for all 12 tickers | |
| [ ] | Add the backend and frontend as services in `docker-compose.yml` | `docker compose up` starts the whole stack | |

## Phase 7: Production hardening (last)

| ✓ | Item | Done when | Owner |
|---|---|---|---|
| [ ] | DAG schedule (parked on purpose until now), e.g. weekdays after market close | Runs on its own; failures are visible | |
| [ ] | Share-count and market-cap cross-checks in `validation.py` | Implemented, or explicitly descoped with a reason | |
| [ ] | CI with GitHub Actions: `pytest` + `dbt parse` on every PR (no production credentials) | Checks are required before a PR can merge | |
| [ ] | Final architecture diagram, docs pass, and demo script | Someone new can follow the docs and run the project end to end | |
