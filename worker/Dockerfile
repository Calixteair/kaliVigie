# Contexte de build = racine du dépôt : docker build -f worker/Dockerfile .
FROM python:3.13.9-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY worker/requirements.txt /src/requirements.txt
RUN /opt/venv/bin/pip install --require-hashes -r /src/requirements.txt
COPY worker/pyproject.toml /src/pyproject.toml
COPY worker/kalivigie_worker /src/kalivigie_worker
RUN /opt/venv/bin/pip install --no-deps /src

FROM python:3.13.9-slim-bookworm
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MIGRATIONS_DIR=/app/db/migrations \
    PACKS_DIR=/app/packs
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin worker
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY db/migrations/ /app/db/migrations/
COPY packs/ /app/packs/
USER 10001
ENTRYPOINT ["python", "-m", "kalivigie_worker"]
CMD ["run"]
HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD ["python", "-m", "kalivigie_worker", "check"]
