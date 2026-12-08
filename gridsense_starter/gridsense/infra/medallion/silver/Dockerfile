FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    DATA_RAW=/app/data/raw CLEAN_DIR=/app/clean \
    MODEL_DIR=/app/services/anomaly/models
WORKDIR /app
COPY gridsense/services/anomaly/requirements.txt /tmp/anomaly-requirements.txt
COPY gridsense/infra/medallion/silver/requirements.txt /tmp/medallion-requirements.txt
RUN pip install --no-cache-dir -r /tmp/anomaly-requirements.txt -r /tmp/medallion-requirements.txt \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/data/raw /app/clean /app/services/anomaly/models /models \
    && chown -R appuser:appuser /app /models
COPY --chown=appuser:appuser gridsense/services/anomaly/app ./app
COPY --chown=appuser:appuser gridsense/infra/medallion/silver/run.py /opt/medallion/run.py
COPY --chown=appuser:appuser gridsense/infra/medallion/silver/worker.py /opt/medallion/worker.py
USER appuser
CMD ["python", "/opt/medallion/run.py"]
