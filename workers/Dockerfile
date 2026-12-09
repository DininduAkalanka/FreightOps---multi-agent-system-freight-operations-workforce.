FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/backend:/app \
    QUARANTINE_STORAGE_DIR=/var/lib/freightops/quarantine

WORKDIR /app

RUN groupadd --system --gid 10001 worker \
    && useradd --system --uid 10001 --gid worker --create-home worker \
    && mkdir -p /var/lib/freightops/quarantine \
    && chown -R worker:worker /var/lib/freightops

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --upgrade pip==25.0.1 && pip install -r /app/requirements.txt

COPY backend /app/backend
COPY workers /app/workers

USER worker

CMD ["celery", "-A", "workers.celery_app:celery_app", "worker", "--loglevel=INFO"]
