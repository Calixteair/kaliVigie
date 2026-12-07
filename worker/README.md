# kalivigie_worker

Worker Python de kaliVigie : migrations SQL, planificateur, collecte (à partir de P1).

## Commandes

```
python -m kalivigie_worker migrate   # applique db/migrations/NNNN_*.sql
python -m kalivigie_worker check     # code 0 si DB joignable et aucune migration en attente
python -m kalivigie_worker run       # migrate puis boucle du planificateur (heartbeat 60 s)
```

## Variables d'environnement

`DATABASE_URL` (obligatoire), `LOG_LEVEL` (défaut `INFO`), `MIGRATIONS_DIR` (défaut
`db/migrations` à la racine du dépôt ; `/app/db/migrations` dans l'image). Les autres variables
(Miniflux, OpenRouter, ntfy, SMTP) sont optionnelles en P0 : voir `docs/p0-contrat.md`.

## Développement

```
cd worker
python3.13 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-dev.txt && .venv/bin/pip install --no-deps -e .
.venv/bin/ruff check .
DATABASE_URL=postgresql://... .venv/bin/pytest   # les tests base de données sont sautés sans DATABASE_URL
```

Les tests créent un schéma Postgres jetable et un dossier de migrations temporaire.

## Dépendances verrouillées

`requirements.txt` (runtime, utilisé par l'image) et `requirements-dev.txt` (runtime + pytest/ruff)
sont générés avec hashes depuis `pyproject.toml` ; ne pas les éditer à la main. Regénération :

```
cd worker
uv pip compile pyproject.toml --generate-hashes --python-version 3.13 -o requirements.txt
uv pip compile pyproject.toml --extra dev --generate-hashes --python-version 3.13 -o requirements-dev.txt
```

(`pip-compile --generate-hashes [--extra dev]` convient aussi.) Commande CI :
`cd worker && pip install --require-hashes -r requirements-dev.txt && pip install --no-deps -e . && ruff check . && pytest`

## Image

`docker build -f worker/Dockerfile .` depuis la racine du dépôt (embarque `db/migrations/` et
`packs/`, qui doivent exister). Utilisateur non root, healthcheck = `check`.
