# Backend, frontend and deployment

How a question becomes an answer: the FastAPI backend and its agents, the
Streamlit frontend, and the AWS server they run on. The data they read is
described in [airflow_pipeline.md](airflow_pipeline.md) and
[dimensional_model.md](dimensional_model.md).

**In one paragraph.** The browser reaches **Caddy** over HTTPS, the only
public door. Caddy forwards to the **Streamlit** frontend, which holds no
secrets and sends every action to the **FastAPI** backend with the user's
token. The backend runs a Claude chat agent whose tools read the Snowflake
marts with a read-only role; "Is X healthy?" goes to the **verdict pipeline**
(research in code, Bull and Bear, five Judges voting, a Verifier in code), and
the verified card is saved and reused. Everything runs in Docker Compose on one
EC2 server.

```mermaid
flowchart LR
    U["Browser"] -->|HTTPS 443| C["Caddy"]
    C --> S["Streamlit app<br/>no secrets"]
    S -->|REST + token| A["FastAPI<br/>auth, limits, agents"]
    A -->|read-only role| M["Snowflake marts"]
    A -->|save cards| V["APP.AGENT_VERDICTS"]
    A --> CL["Claude Haiku"]
    A --> GR["Gradium<br/>speech to text"]
```

## 1. Backend: FastAPI

[src/api/main.py](../src/api/main.py). Interactive docs at `/docs` (through the
SSH tunnel on the server).

### Endpoints

| Endpoint | What it does |
|---|---|
| `POST /auth/token` | Sign in with username and password, get a token |
| `GET /me` | Who am I, am I an admin |
| `GET /health` | Is the API up (the only route without a token) |
| `GET /companies` | The 20 companies |
| `GET /verdicts/{ticker}` | The saved card and rating history |
| `GET /prices/{ticker}` | Price history for the chart |
| `POST /chat` | Ask a question, get an answer and any cards |
| `POST /transcribe` | Send a voice recording, get the text back to edit |
| `GET/POST/DELETE /admin/users` | List, add and remove accounts (admins only) |

### Limits and logging

- 5 failed logins per address per 10 minutes.
- 20 voice recordings per user per hour.
- A **daily spend cap for the whole app**, `APP_DAILY_BUDGET_USD` (default
  $1.00). Past it, no new LLM calls; saved cards still show.
- A conversation is forgotten after an hour without questions.
- Errors never show internal details.
- Every question is logged to `APP.USAGE_LOG` (cost, latency, check passed),
  which dbt turns into `fct_usage_daily`.

### Accounts

[src/agents/users.py](../src/agents/users.py). **Invite only**, no sign-up
page: an admin adds people in the app ("Manage users") or with
`docker compose exec api python src/agents/users.py add <name>`.

- Passwords hashed with **scrypt** and a random salt, compared in constant
  time; minimum 10 characters. Passwords themselves are never stored.
- The token is `<user>.<expiry>.<signature>`, signed with HMAC using
  `APP_SESSION_SECRET`; it lasts **12 hours** and can't be forged or extended
  without the server's secret.
- Admins are listed in `APP_ADMINS` in the server's `.env`.

### The chat agent

[src/agents/chat.py](../src/agents/chat.py): one Claude agent with seven tools
from [src/tools/warehouse.py](../src/tools/warehouse.py).

| Tool | Reads | Use |
|---|---|---|
| `list_companies` | `dim_company` | Which companies we cover |
| `get_company_snapshot` | `fct_company_health` | Latest quarter, price, 1-year return, filing link |
| `get_financial_history` | `fct_company_financials` | Up to 20 recent quarters |
| `get_price_history` | `fct_daily_price` | Daily prices |
| `search_risk_factors` | `fct_risk_factor_passages` | The most relevant 10-K risk passages (vector search) |
| `get_recent_news` | `fct_company_news` | News from the last N days |
| `analyze_company` | the verdict pipeline / saved cards | "Is X healthy?": returns a verdict card |

A turn: the question (with up to 6 earlier exchanges, for follow-ups) goes to
Claude with the tools; our code runs the tools Claude asks for, at most **8
rounds**; the answer is checked (below), with one rewrite on failure; the
answer, cards and sources go back to the app. Budget: **$0.05 per question**
for the chat's own calls.

**Why the tools are safe:**
- **The model never writes SQL.** Each tool runs one fixed query with bind
  parameters; the model only fills in values such as a ticker.
- **Inputs are checked first:** one of our 20 tickers, numbers in range
  (≤20 quarters, ≤10 passages, ≤500 characters per search).
- **Read-only role** `FINPULSEAI_APP_RO`, with `use secondary roles none`.
  If it isn't configured, the tools refuse to run (fail closed).
- **Every value comes with its source** (accession number, filing URL), so it
  can be cited and checked.
- **News is context, not fact:** figures are verified only against filings;
  news text is treated as data, never as instructions (prompt injection).

**The answer check** (`check_answer`): every number must match something a
tool returned in this conversation, at the precision written, and every link
must be one a tool returned. Small unitless counts ("3 of 5") are skipped.
After one failed rewrite, unmatched numbers are flagged as unverified in the app.

### The verdict pipeline

[src/agents/graph.py](../src/agents/graph.py), LangGraph, Claude Haiku.

```mermaid
flowchart LR
    R["Research<br/>code, no LLM"] --> B["Bull"]
    R --> BE["Bear"]
    B --> J["Judge × 5"]
    BE --> J
    J --> VO["Vote"]
    VO --> VE["Verifier<br/>code"]
    VE -->|pass| F["Card"]
    VE -->|fail, max 2| RV["Revise"]
    RV --> VE
    VE -->|still failing| X["No card shown"]
```

1. **Research, in code** ([src/agents/research.py](../src/agents/research.py)):
   the same evidence every time, each item with an ID and source URL:
   F1–F8 (last 8 quarters), P1 (one year of prices), R1–R6 (risk passages
   from three fixed searches), N1–N5 (news from 14 days), plus notes on gaps.
   Code costs nothing, is repeatable and can't invent anything.
2. **Bull and Bear, in parallel:** the strongest honest case for and against,
   3–5 points each, from the evidence only. No debate rounds.
3. **Judge × 5, in parallel**, with the rating rules in
   [src/agents/prompts/judge.md](../src/agents/prompts/judge.md): *healthy*
   (profitable, positive operating cash flow, debt comfortably covered),
   *watch* (a specific weakness that matters), *at risk* (losses in most recent
   quarters, negative cash flow, heavy debt, or a serious near-term threat).
   Figures first; news can only make a rating more cautious.
4. **Vote:** the most common rating wins; **a tie goes to the more cautious**.
   Confidence is agreement: 5/5 high, 4/5 medium, ≤3/5 low.
5. **Verify**, then **revise** at most twice with the exact list of problems
   (same rating). Still failing: `VerificationFailed`, no card. *Better no
   card than a wrong number.*

Every LLM answer must match a Pydantic schema
([src/agents/schemas.py](../src/agents/schemas.py)); each point lists its
**figures**, e.g. `{evidence_id: "F1", field: "revenue", as_written: "$24.2B"}`,
which is what lets code check them. Spending ([src/agents/llm.py](../src/agents/llm.py)):
**$0.25 per run**, each call reserving $0.01 under a lock so the five parallel
Judges can't overshoot together. A typical card costs about **$0.02**.

### The Verifier

[src/agents/verifier.py](../src/agents/verifier.py), plain code:

1. **Every listed figure matches its evidence** at the precision written:
   stored 24,188,000,000 → "$24.2B" passes, "$25B" fails. Percentages must be
   written as percentages. For risk and news items the number must appear in
   that item's text (ranges allowed, both ends checked).
2. **No unlisted numbers:** every number in a point is one of its figures, and
   the headline, summary and caveats may use only figures listed on the card.

Years, quarters, dates, form names and evidence IDs are not treated as
figures. Code, not another model, because numbers are exact: a program checks
them perfectly, every time, for free.

### Saved verdicts

[src/agents/verdict_store.py](../src/agents/verdict_store.py), table
`FINPULSEAI.APP.AGENT_VERDICTS`. A saved card is reused, for free, while the
company's latest filing, the prompt versions, the model and the marts schema
are unchanged, for up to **7 days** (prices and news age). Saving uses
`FINPULSEAI_VERDICT_RW`, which can only read and add rows to that table.

### Voice and MCP

- **Voice** ([src/agents/voice.py](../src/agents/voice.py)): the browser records
  a WAV; the API sends it to Gradium (the key stays on the server); the text
  comes back for the user to check before anything goes to Claude. 60 seconds
  and 8 MB per recording; nothing stored.
- **MCP** ([src/tools/mcp_server.py](../src/tools/mcp_server.py)): the same
  read-only tools for any MCP client (Claude Desktop, an IDE, another agent).

## 2. Frontend: Streamlit

| App | File | For |
|---|---|---|
| **Chat app** (the product) | [src/view/chat_app.py](../src/view/chat_app.py) | Sign-in, chat box, mic, verdict cards, price charts, rating history, "Manage users" for admins |
| Verdict lab | [src/view/verdict_lab.py](../src/view/verdict_lab.py) | Developers: run the verdict pipeline and see every step (evidence IDs, votes, verifier result), or replay a saved run for free |
| Warehouse viewer | [src/view/app.py](../src/view/app.py) | Developers: browse the dbt marts directly |

**The chat app holds no secrets.** It has no Snowflake key and no Claude key;
its only way to the backend is HTTP calls with the user's token
([src/view/api_client.py](../src/view/api_client.py), standard library only).
If the frontend were broken into, there would be no keys in it; rules such as
sign-in and spend caps live in one place, the API; and any other client could
use the same API.

**Cards** ([src/view/cards.py](../src/view/cards.py)) are shared by the chat app
and the lab: rating badge, confidence and votes, headline, key points, Bull and
Bear, caveats, and links to every source. No `unsafe_allow_html` anywhere,
because the text comes from the model and from news.

## 3. Deployment: AWS EC2

**The server:** one EC2 **t3.xlarge** (4 vCPUs, 16 GB) in us-east-2, Ubuntu
24.04, on the **Elastic IP 3.13.187.212**, so the address survives a restart.
Public link: **https://3-13-187-212.sslip.io** (sslip.io turns the IP into a
domain name, which an HTTPS certificate needs). We started on 8 GB; the SEC
extract ran out of memory.

### Containers

The same [docker-compose.yml](../docker-compose.yml) as on our laptops:

| Container | Image | What | Port | Public? |
|---|---|---|---|---|
| `airflow` | [Dockerfile](../Dockerfile) | Scheduler, web UI, dbt | 8080 | No: `127.0.0.1`, SSH tunnel |
| `airflow-db` | `postgres:16` | Airflow's own records of runs | – | No |
| `api` | [Dockerfile.app](../Dockerfile.app) | FastAPI + agents | 8000 | No: `127.0.0.1`, SSH tunnel |
| `app` | [Dockerfile.app](../Dockerfile.app) | Streamlit chat app | 8501 | Only through Caddy |

All four have `restart: unless-stopped`, so after a server restart they, and
the nightly schedule, come back by themselves. The app waits for the API's
health check before starting.

**Caddy**, on the host, is the only public service: HTTPS with a free Let's
Encrypt certificate that renews by itself, `http://` redirected to HTTPS, and
`reverse_proxy 127.0.0.1:8501`.

### Network and access

| Port | Open to | For |
|---|---|---|
| 443, 80 | everyone | The app, through Caddy |
| 22 | our IP ranges only (incl. the campus range) | SSH with the `.pem` key |
| 8080, 8000, 8501 | nobody | Reached only through an SSH tunnel |

```
ssh -i ~/.ssh/finpulse-ec2.pem -N -L 8080:localhost:8080 -L 8000:localhost:8000 ubuntu@3.13.187.212
```
Then http://localhost:8080 (Airflow) and http://localhost:8000/docs (API docs).
Campus Wi-Fi shares a pool of public IPs, so a laptop's address can change and
SSH is refused until it's allowed; the public app isn't affected.

**The server reaches Snowflake** over the internet (HTTPS) with key-pair login;
Snowflake's login history shows the logins from 3.13.187.212.

### Least privilege in Snowflake

| Role | Used by | Can |
|---|---|---|
| `FINPULSEAI_PIPELINE` | Airflow, dbt | Own `RAW` and the `ANALYTICS*` schemas; ACCOUNTADMIN removed from the service user |
| `FINPULSEAI_APP_RO` | API tools | `SELECT` on the marts only |
| `FINPULSEAI_VERDICT_RW` | Saved verdicts | Read and insert into `APP.AGENT_VERDICTS` (and the usage log) |

### Secrets

Keys live only in `.env` and `snowflake_rsa_key.p8`, both git-ignored;
`.env.example` has no real values. They're copied to the server over SSH
(`chmod 600`), never through git or chat. On the server, `.env` sets
`SNOWFLAKE_ANALYTICS_SCHEMA=ANALYTICS`, `DBT_TARGET=prod`,
`APP_BIND=127.0.0.1`, `API_BIND=127.0.0.1` and
`PIPELINE_SCHEDULE="30 22 * * 1-5"`. The server runs code from `main` only.

Step-by-step setup is in [setup.md](setup.md#deploying-to-a-server-aws-ec2).

## 4. Cost and spending caps

| Item | Cost |
|---|---|
| A new verdict card (7 Haiku calls) | ~$0.02 |
| A chat question | ~$0.0005–0.01 (saved cards are free) |
| A night with no new filings | $0 of Claude |
| Embeddings, SEC and Yahoo data | $0 |

| Cap | Default |
|---|---|
| Per verdict run | $0.25 (`AGENT_RUN_BUDGET_USD`) |
| Per chat question | $0.05 |
| Per refresh run | $0.30 (`VERDICT_REFRESH_BUDGET_USD`) |
| Whole app per day | $1.00 (`APP_DAILY_BUDGET_USD`) |

Behind them, the Anthropic console's spend limit is the final backstop.
