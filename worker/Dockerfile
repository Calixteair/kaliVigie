# Contexte de build = racine du dépôt : docker build -f worker/Dockerfile .
FROM python:3.13.18-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY worker/requirements.txt /src/requirements.txt
RUN /opt/venv/bin/pip install --require-hashes -r /src/requirements.txt
# Modèle d'embeddings (ONNX) embarqué au build : aucun téléchargement au démarrage. Il est avant
# le code du worker pour que la couche (470 Mo) reste en cache tant que le modèle ne change pas.
# Révision et empreintes sha256 sont ceux de worker/kalivigie_worker/embeddings.py (un test les
# compare) ; une empreinte différente fait échouer le build.
ARG EMBEDDING_MODEL=intfloat/multilingual-e5-small
ARG EMBEDDING_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3
ARG EMBEDDING_SHA256_MODELE=ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665
ARG EMBEDDING_SHA256_TOKENIZER=0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39
RUN /opt/venv/bin/python - <<'PYTHON'
import hashlib, os, sys
from huggingface_hub import hf_hub_download

attendu = {
    "onnx/model.onnx": os.environ["EMBEDDING_SHA256_MODELE"],
    "onnx/tokenizer.json": os.environ["EMBEDDING_SHA256_TOKENIZER"],
}
for fichier, empreinte in attendu.items():
    chemin = hf_hub_download(
        os.environ["EMBEDDING_MODEL"], fichier,
        revision=os.environ["EMBEDDING_REVISION"], cache_dir="/app/models",
    )
    with open(chemin, "rb") as f:
        obtenu = hashlib.file_digest(f, "sha256").hexdigest()
    if obtenu != empreinte:
        sys.exit(f"empreinte sha256 inattendue pour {fichier} : {obtenu} (attendu {empreinte})")
PYTHON
COPY worker/pyproject.toml /src/pyproject.toml
COPY worker/kalivigie_worker /src/kalivigie_worker
RUN /opt/venv/bin/pip install --no-deps /src

FROM python:3.13.18-slim-bookworm
ARG EMBEDDING_MODEL=intfloat/multilingual-e5-small
ARG EMBEDDING_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MIGRATIONS_DIR=/app/db/migrations \
    PACKS_DIR=/app/packs \
    EMBEDDING_CACHE=/app/models \
    EMBEDDING_MODEL=$EMBEDDING_MODEL \
    EMBEDDING_REVISION=$EMBEDDING_REVISION \
    HF_HUB_OFFLINE=1
# Correctifs de sécurité Debian publiés depuis l'image de base (Trivy bloque les CRITICAL corrigés)
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin worker
COPY --from=build /opt/venv /opt/venv
COPY --from=build /app/models /app/models
WORKDIR /app
COPY db/migrations/ /app/db/migrations/
COPY packs/ /app/packs/
USER 10001
ENTRYPOINT ["python", "-m", "kalivigie_worker"]
CMD ["run"]
HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD ["python", "-m", "kalivigie_worker", "check"]
