FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CLEAN_DIR=/app/clean
WORKDIR /app
COPY gridsense/infra/medallion/gold/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 appuser
COPY gridsense/infra/medallion/gold/app.py ./app.py
USER appuser
CMD ["python", "app.py"]
