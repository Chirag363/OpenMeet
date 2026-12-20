FROM ghcr.io/astral-sh/uv:0.11.26 AS uv
FROM python:3.13-slim-bookworm

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 && rm -rf /var/lib/apt/lists/* \
    && uv sync --locked --no-dev && useradd --system --uid 10001 openmeet \
    && install -d -m 0700 -o openmeet /var/lib/openmeet
COPY openmeet_api ./openmeet_api
COPY migrations ./migrations
USER openmeet
EXPOSE 8000
CMD ["uvicorn", "openmeet_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
