# syntax=docker/dockerfile:1
# One image for every W.A.R.P process group (§11). No secrets in any layer: they arrive as Fly secrets at runtime.

FROM node:22-alpine AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FRONTEND_DIST_DIR=/app/frontend_dist \
    PORT=8080
WORKDIR /app
COPY pyproject.toml README.md ./
COPY backend/warp ./backend/warp
RUN pip install . && rm -rf backend build
COPY --from=frontend /fe/dist ./frontend_dist
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin warp
USER 10001
EXPOSE 8080
CMD ["python", "-m", "warp.entrypoints.web"]
