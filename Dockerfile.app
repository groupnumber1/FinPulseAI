# The chat app (src/view/chat_app.py): Streamlit + the agents + read-only
# warehouse tools. Separate from the Airflow image (Dockerfile), which has
# Airflow's pinned dependencies; this one installs exactly uv.lock.
FROM python:3.11-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.13 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# Dependencies first, in their own layer, so code changes rebuild in seconds.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
# The company list (extract/companies.py reads it).
COPY dbt/seeds ./dbt/seeds
# The app's look (theme, fonts, no developer menu for visitors).
COPY .streamlit ./.streamlit

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app/src \
    FINPULSEAI_DATA_DIR=/app/data
# Secrets and the Snowflake key path are given to the api service only
# (docker-compose.yml); the app container runs with neither.

# Not root. data/ (saved runs, today's spend, the embedding model) is a mount.
RUN useradd --uid 1000 --create-home app
USER app

EXPOSE 8501
CMD ["streamlit", "run", "src/view/chat_app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", \
     "--browser.gatherUsageStats=false"]
