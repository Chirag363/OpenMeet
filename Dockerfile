# The console is built to plain files, so the finished image has no Node.js.
FROM node:24-bookworm-slim AS web
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.11.26 AS uv

FROM python:3.13-slim-bookworm AS packages
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --locked --no-dev --compile-bytecode --no-cache

FROM python:3.13-slim-bookworm
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    OPENMEET_WEB_DIR=/app/web OPENMEET_RUN_WORKER=1
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 openmeet && install -d -m 0700 -o openmeet /var/lib/openmeet
COPY --from=packages /app/.venv ./.venv
COPY apps/api/openmeet_api ./openmeet_api
COPY apps/api/migrations ./migrations
COPY --from=web /web/out ./web
USER openmeet
EXPOSE 8000
# Live event streams never end by themselves, so a shutdown must not wait for them.
CMD ["uvicorn", "openmeet_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log", "--timeout-graceful-shutdown", "5"]
