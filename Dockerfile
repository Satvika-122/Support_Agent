FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/hf-cache \
    HUGGINGFACE_HUB_CACHE=/hf-cache/hub \
    TRENDLY_ORDERS_PATH=/app/data/orders.json \
    TRENDLY_POLICY_PATH=/app/data/trendly_policy.md \
    TRENDLY_LOG_LEVEL=INFO

WORKDIR /app

RUN adduser --disabled-password --gecos "" appuser \
    && mkdir -p /hf-cache \
    && chown -R appuser:appuser /hf-cache

COPY requirements.txt .

RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY app ./app
COPY frontend ./frontend
COPY data ./data

RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
