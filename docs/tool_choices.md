# Tool choices

Why FinPulseAI uses each tool, what else we considered, and why we didn't use
it. Where a choice could be measured, we measured it instead of guessing.

## Data layer

| Tool | Why | Alternatives | Why not |
|---|---|---|---|
| **SEC EDGAR** (filings, XBRL facts, 10-K risk factors) | Official, free, legally filed figures: the ground truth behind "every number is checked" | Paid data APIs (Bloomberg, FactSet); scraped finance sites | Paid APIs cost thousands a year; scraped sites are secondhand and can be wrong |
| **Yahoo Finance** (`yfinance`, daily prices) | Free daily prices with 5 years of history | Alpha Vantage, Polygon | Free tiers are tightly rate-limited; prices support the analysis, they aren't its core |
| **Tavily** (news) | A search API built for LLMs: clean snippets, publish dates, a news mode, domain allow-lists and exact-phrase matching | Google or Bing search APIs, Exa, NewsAPI | Google and Bing return raw pages that need scraping; Exa overlaps (we chose one); NewsAPI's free tier delays articles |
| **Airflow** (orchestration) | The common standard for scheduled pipelines: retries, logs, a UI, and per-run parameters (e.g. one ticker) | cron, Prefect, Dagster | cron has no retries or visibility; Prefect and Dagster are good but less widely used |
| **Snowflake** (warehouse) | A cloud SQL warehouse with built-in `VECTOR` similarity search, so retrieval needs no second database, and roles fine-grained enough to give the agents SELECT on the marts only | PostgreSQL, BigQuery, a vector database (Pinecone, Chroma) | Postgres needs hosting and extensions; a separate vector store is a second copy of the data outside the read-only role, the grants and the dbt tests |
| **dbt** (transformations) | SQL models with tests (128), documentation and lineage; personal dev schemas and a production build from `main` | Plain SQL scripts, pandas | No tests or lineage, and changes break silently |
| **Local embeddings** (`fastembed`, `BAAI/bge-small-en-v1.5`) | Free, CPU-only, and nothing leaves the machine; 11 of 11 retrieval questions answered at rank 1 | OpenAI embeddings, Snowflake Cortex | OpenAI costs per run; Cortex embedding functions are not available on trial accounts |

## AI layer

| Tool or technique | Why | Alternatives | Why not |
|---|---|---|---|
| **MCP** (Model Context Protocol) | The open standard for exposing tools to LLMs: the six warehouse tools work in any MCP client, not only our app | Tool definitions written for one framework | Locks the tools to one application |
| **LangGraph** (workflow) | Expresses the verdict pipeline as an explicit graph: parallel Bull and Bear steps, a vote, and a bounded revise loop | Plain Python; CrewAI, AutoGen | Plain Python works but hides the structure; CrewAI and AutoGen are built around agents conversing freely, which our experiment found doesn't improve accuracy |
| **Claude Haiku 5.5** | Accurate enough when grounded in tools (100% on 120 test questions) at ~$0.02 per verdict | Larger Claude models, other providers' models, self-hosted open models | Larger models cost 20–40× more with no accuracy headroom on grounded questions; open models need GPU hosting |
| **Structured outputs + Pydantic** | Answers arrive validated against a schema, so code can read every figure and its source | Asking for JSON in the prompt | Format errors need parsing and repair, and a malformed answer can slip through |
| **Majority vote of 5 Judge samples** | Our experiment: voting 75% vs. two-round debate 73% at ~5× fewer tokens. Agreement rate gives a measured confidence | Multi-agent debate (Bull and Bear arguing back and forth) | Debate fixed about as many answers as it broke (25 vs. 22), as Choi et al. (NeurIPS 2025) predict |
| **A verifier in code** | The figures are exact, so a program checks them perfectly and for free | An LLM-as-judge checker | An LLM checking an LLM can share its mistakes, and costs per call |
| **Research step in code** | The same tool calls every time: free, reproducible, and nothing to hallucinate | A research agent choosing tools | More cost and variance for a fixed set of evidence |

## App and operations

| Tool | Why | Alternatives | Why not |
|---|---|---|---|
| **FastAPI** (backend) | Holds every secret and limit in one place; typed requests (Pydantic), token sign-in and interactive docs at `/docs`; any client can use it | Flask, Django REST; the app calling Snowflake and Claude itself | Flask has no built-in validation or docs; Django is heavy for six endpoints; an app with its own keys puts secrets next to the UI |
| **Streamlit** (frontend) | A working web app in Python, fast to build and change; it only calls the API | React or Next.js | A second codebase and language, not needed for this scope; the API means it could be swapped later |
| **Docker + Docker Compose** | The same stack on every laptop and on the server | Installing services by hand | "Works on my machine" problems |
| **AWS EC2** (planned) | One server runs the whole stack, including Airflow, on teammates' student credits; on the Free plan, no bill is possible | Streamlit Community Cloud, Render | Easier, but cannot run Airflow and gives less control |
| **uv** | Fast, reproducible environments from a lock file | pip, conda | Slower and less reproducible |
| **Gradium** (voice input) | Speech-to-text over a simple REST API, on free hackathon credits | Browser speech APIs, Whisper | Browser APIs vary by browser; self-hosted Whisper needs more compute |

## In one sentence

Each tool was chosen for a specific requirement: official data, tested
transformations, read-only access for the agents, and cheap but accurate
grounding. Where it mattered, we measured instead of guessing: debate vs.
voting, accuracy with and without tools, and what caching actually saved.
