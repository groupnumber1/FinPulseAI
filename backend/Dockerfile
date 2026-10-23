# Build context is the repo root (see docker-compose.yml) so agents/, mcp_tools/, rag/ are available.
FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ backend/
COPY agents/ agents/
COPY mcp_tools/ mcp_tools/
COPY rag/ rag/
EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
