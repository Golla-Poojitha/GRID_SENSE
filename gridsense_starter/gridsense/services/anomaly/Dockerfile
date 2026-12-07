# Anomaly service image: small base, pinned dependencies, non-root user, health check.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CLEAN_DIR=/app/clean \
    MODEL_DIR=/app/models \
    DATA_RAW=/app/data/raw

WORKDIR /app

# Install dependencies first, so Docker can reuse this layer when only code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy only the code. Data, clean tables and models are mounted as volumes, never baked in.
COPY app ./app
COPY scripts ./scripts

# Run as a normal user, not root.
RUN useradd --create-home --uid 10001 appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]