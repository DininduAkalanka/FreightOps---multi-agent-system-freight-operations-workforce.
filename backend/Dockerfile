FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    QUARANTINE_STORAGE_DIR=/var/lib/freightops/quarantine

WORKDIR /app

RUN groupadd --system --gid 10001 appgroup \
    && useradd --system --uid 10001 --gid appgroup --create-home appuser \
    && mkdir -p /var/lib/freightops/quarantine \
    && chown -R appuser:appgroup /var/lib/freightops

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --upgrade pip==25.0.1 && pip install -r /app/requirements.txt

COPY backend /app/backend

WORKDIR /app/backend
USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
