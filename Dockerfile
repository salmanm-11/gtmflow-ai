# One container with the API, the built frontend and in-process background tasks.
# For small deployments such as a single Render or Railway service. See docs/deployment.md.
FROM node:24-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    STATIC_DIR=/app/static TASK_MODE=inline PORT=8000
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt && useradd --uid 10001 --create-home app
COPY backend/ ./
COPY --from=web /web/dist ./static
USER app
EXPOSE 8000
# RENDER_EXTERNAL_URL is set by Render and is only a default for the public addresses.
CMD ["sh", "-c", "export FRONTEND_URL=${FRONTEND_URL:-${RENDER_EXTERNAL_URL:-http://localhost:$PORT}} PUBLIC_API_URL=${PUBLIC_API_URL:-${RENDER_EXTERNAL_URL:-http://localhost:$PORT}} && python -m app.cli migrate ${STARTUP_SEED:+seed} && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --no-access-log"]
