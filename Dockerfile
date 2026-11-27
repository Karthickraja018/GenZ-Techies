FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright PORT=10000
WORKDIR /srv

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && playwright install --with-deps --only-shell chromium

COPY backend backend
COPY demo-shop demo-shop
RUN useradd --create-home app && mkdir -p backend/runs && chown app backend/runs
USER app

WORKDIR /srv/backend
# one process only: the queue worker and the rate limiter live inside it
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
