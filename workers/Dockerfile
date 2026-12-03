FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/backend:/app

WORKDIR /app

RUN groupadd --system worker && useradd --system --gid worker --create-home worker

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --upgrade pip==25.0.1 && pip install -r /app/requirements.txt

COPY backend /app/backend
COPY workers /app/workers

USER worker

CMD ["celery", "-A", "workers.celery_app:celery_app", "worker", "--loglevel=INFO"]
