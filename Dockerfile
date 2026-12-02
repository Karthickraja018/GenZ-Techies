FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright PORT=10000
WORKDIR /srv

COPY backend/requirements.txt .
# libatomic1: Playwright's bundled Node needs it and the slim image does not ship it
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
 && pip install --no-cache-dir -r requirements.txt \
 && playwright install --with-deps --only-shell chromium \
 && rm -rf /var/lib/apt/lists/*

COPY backend backend
COPY demo-shop demo-shop
RUN useradd --create-home app && mkdir -p backend/runs && chown app backend/runs
USER app

WORKDIR /srv/backend
# one process: the queue worker and the model rate limiter live inside it (a worker of its own: python -m app.worker)
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
