FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

WORKDIR /app

COPY pyproject.toml README.md /app/
COPY agents /app/agents
COPY shared /app/shared
COPY workflows /app/workflows
COPY gateway /app/gateway
COPY tests /app/tests

RUN pip install --no-cache-dir -e .

CMD ["uvicorn", "gateway.main:app", "--host", "0.0.0.0", "--port", "8000"]
