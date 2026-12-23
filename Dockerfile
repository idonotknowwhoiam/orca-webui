FROM node:24.24.0-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13.11-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/ ./
RUN uv sync --locked --no-dev
COPY --from=frontend /build/dist /app/static
RUN mkdir -p /var/lib/orca-server/files
ENV PATH="/app/.venv/bin:${PATH}" ORCA_STATIC_ROOT=/app/static
EXPOSE 8000
CMD ["uvicorn", "orca_server.main:app", "--host", "0.0.0.0", "--port", "8000"]
