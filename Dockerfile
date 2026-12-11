ARG NODE_IMAGE=node:24-bookworm-slim
ARG PYTHON_IMAGE=python:3.12-slim-bookworm
FROM ${NODE_IMAGE} AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM ${PYTHON_IMAGE}
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BOLE_DATA_DIR=/app/.local/data

# Shanzp: database and login credentials are supplied at container startup.

RUN sed -i 's|http://deb.debian.org/debian-security|https://mirrors.aliyun.com/debian-security|g; s|http://deb.debian.org/debian|https://mirrors.aliyun.com/debian|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30 update \
    && apt-get install -y --no-install-recommends fonts-wqy-microhei \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt ./
RUN --mount=type=bind,target=/build-context \
    if [ -d /build-context/wheelhouse ]; then \
        pip install --no-cache-dir --no-index --find-links=/build-context/wheelhouse -r requirements.txt; \
    else \
        pip install --no-cache-dir --index-url https://mirrors.aliyun.com/pypi/simple/ --timeout 30 --retries 2 -r requirements.txt; \
    fi
COPY backend/ ./backend/
COPY --from=frontend /build/dist ./frontend/dist
RUN useradd --create-home bole \
    && mkdir -p /app/.local/data \
    && chown -R bole:bole /app/.local
USER bole
EXPOSE 8000
CMD ["sh", "-c", "python -m backend.init_db && exec python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --no-access-log"]
