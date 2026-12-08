# Knowledge service image: slim base, pinned dependencies, non-root user, healthcheck.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DOCS_DIR=/app/data/raw/documents \
    CURATED_DOCS_DIR=/app/curated-documents \
    INDEX_DIR=/app/index

WORKDIR /app

COPY requirements-local.txt ./requirements-local.txt
# The Compose stack uses the deterministic hash embedder and stub LLM. Keep the
# heavyweight sentence-transformers/PyTorch backend opt-in for local builds.
RUN pip install --no-cache-dir -r requirements-local.txt

COPY app ./app
COPY scripts ./scripts
COPY docs ./curated-documents

RUN mkdir -p /app/index && useradd --create-home --uid 10001 appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
