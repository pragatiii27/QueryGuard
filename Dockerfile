# The hosted version: the API and the built website in one image.
# On your own computer you do not need this. Use start.cmd or the steps in README.md.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /srv/backend
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/srv/backend/.venv/bin:$PATH" WEB_DIR=/srv/web
COPY backend/pyproject.toml backend/uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --locked --no-dev --no-cache
COPY backend/ ./
COPY --from=web /web/dist /srv/web
COPY start-hosted.sh /srv/
RUN useradd --system app
USER app
CMD ["sh", "/srv/start-hosted.sh"]
