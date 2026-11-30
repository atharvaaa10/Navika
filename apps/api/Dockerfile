# Multi-stage Dockerfile for FolioPilot API service using uv

# Base image with Python 3.12 and uv pre-installed
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS base

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# --- Development stage ---
FROM base AS development

# Copy dependency specifications
COPY pyproject.toml uv.lock /app/

# Install all dependencies including dev tools
RUN uv sync --no-install-project && sha256sum uv.lock | cut -d' ' -f1 > /app/.venv/.lock-hash

# Copy project files
COPY . /app
RUN chmod +x /app/entrypoint.sh

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# --- Production Builder stage ---
FROM base AS builder

COPY pyproject.toml uv.lock /app/

# Install only runtime dependencies cleanly without dev/test/eval packages
RUN uv sync --frozen --no-dev --no-install-project

# Copy runtime application files only (no tests, scripts, or .env)
COPY alembic.ini /app/alembic.ini
COPY alembic /app/alembic
COPY app /app/app
COPY entrypoint.prod.sh /app/entrypoint.prod.sh
RUN sed -i 's/\r$//' /app/entrypoint.prod.sh && chmod +x /app/entrypoint.prod.sh

# --- Production Final stage ---
FROM python:3.12-slim-bookworm AS production

WORKDIR /app

# Create a non-root system user and group
RUN groupadd -g 10001 foliopilot && \
    useradd -u 10001 -g foliopilot -s /bin/bash -m foliopilot

# Copy only runtime venv, app source, migrations, and prod entrypoint
COPY --from=builder --chown=foliopilot:foliopilot /app/.venv /app/.venv
COPY --from=builder --chown=foliopilot:foliopilot /app/pyproject.toml /app/pyproject.toml
COPY --from=builder --chown=foliopilot:foliopilot /app/alembic.ini /app/alembic.ini
COPY --from=builder --chown=foliopilot:foliopilot /app/alembic /app/alembic
COPY --from=builder --chown=foliopilot:foliopilot /app/app /app/app
COPY --from=builder --chown=foliopilot:foliopilot /app/entrypoint.prod.sh /app/entrypoint.prod.sh

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER foliopilot

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"]

ENTRYPOINT ["/app/entrypoint.prod.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
