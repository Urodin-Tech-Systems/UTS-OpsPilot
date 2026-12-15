# OpsPilot API image (FastAPI).
#
# Build context is the repository root so the locked dependency set in
# pyproject.toml / uv.lock can be installed reproducibly:
#   docker build -f apps/api/Dockerfile .
# Dependencies are installed with `uv sync --frozen --no-install-project`;
# the application source is then copied in and run from source with that
# environment, matching the documented `--app-dir apps/api` invocation.
# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder
WORKDIR /build

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/apps/api \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system opspilot && useradd --system --gid opspilot opspilot

COPY --from=builder /build/.venv /app/.venv
COPY apps/api/opspilot_api /app/apps/api/opspilot_api

USER opspilot
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --retries=12 --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/ready', timeout=4)"

CMD ["python", "-m", "uvicorn", "opspilot_api.main:app", "--app-dir", "apps/api", "--host", "0.0.0.0", "--port", "8000"]
