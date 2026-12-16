FROM python:3.12-slim

WORKDIR /app/backend

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app

ENV LOGS_DIR=/tmp/logs \
    PORT=8080
# ANTHROPIC_API_KEY must be supplied at runtime (never baked into the image).

CMD ["sh", "-c", "uvicorn app.api.main:app --host 0.0.0.0 --port ${PORT}"]
