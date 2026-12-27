# P0 — contrat commun entre les lots

Ce fichier fixe ce que les trois lots du socle (infra, worker, app) doivent respecter pour s'emboîter. Conventions reprises de `~/github/kaliToeic` (Jenkinsfile, compose.yaml, deploy/prod/).

## Arborescence

```
compose.yaml              dev (PC), lot infra
.env.example              lot infra
Jenkinsfile               lot infra
db/migrations/NNNN_*.sql  lot infra (SQL pur, en avant seulement)
deploy/prod/              lot infra (compose durci, agent.hcl, policy.hcl, setup-bao.sh), non déployé en P0
packs/                    vide en P0 (P1)
worker/                   lot worker (package Python kalivigie_worker, Dockerfile, tests)
app/                      lot app (SvelteKit, Dockerfile, tests)
.dockerignore             lot worker (l'image worker se construit depuis la racine)
```

## Base de données

- Image : `pgvector/pgvector:0.8.0-pg16` (version figée).
- Migrations : fichiers `db/migrations/NNNN_nom.sql` (`0001_init.sql`…), appliqués dans l'ordre par **le worker** : `python -m kalivigie_worker migrate`. Suivi dans `schema_migrations(version text primary key, applied_at timestamptz not null default now())`, `version` = nom du fichier sans `.sql`. Chaque fichier s'applique dans une transaction.
- Miniflux utilise la même instance Postgres mais **sa propre base et son propre rôle** (`miniflux`), créés par un script d'init en dev (`db/init/`).
- **Rôles** : le worker se connecte avec le propriétaire (`kalivigie`, il applique les migrations). L'app utilise le rôle `kalivigie_app` : login, ni superuser ni createdb ni createrole, aucun DDL, `select/insert/update/delete` sur les tables et `usage/select` sur les séquences. Le rôle est créé par `db/init/` en dev et à la main en prod (`deploy/prod/README.md`, mot de passe `APP_DB_PASSWORD` dans OpenBao) ; `0001_init.sql` accorde les droits si le rôle existe.
- Les migrations doivent rester rejouables sur une base sans le rôle `kalivigie_app`.
- Dimension des embeddings : **384** (`multilingual-e5-small`).

## Variables d'environnement

| Variable | Utilisé par | P0 |
|---|---|---|
| `DATABASE_URL` | worker (propriétaire), app (`kalivigie_app`) | obligatoire |
| `MINIFLUX_URL`, `MINIFLUX_API_KEY` | worker | optionnel (P1) |
| `OPENROUTER_API_KEY` | worker | optionnel (P3) |
| `NTFY_URL`, `NTFY_TOKEN` (topic par utilisateur, voir docs/p5-contrat.md) | worker | optionnel (P5) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | worker | optionnel (P5) |
| `LOG_LEVEL` | worker | défaut `INFO` |
| `ORIGIN` | app | obligatoire en conteneur |
| `KEYCLOAK_ISSUER`, `KEYCLOAK_CLIENT_ID`, `KEYCLOAK_CLIENT_SECRET`, `SESSION_SECRET` | app | optionnel (P6) |

## Worker

- Python **3.13**, image `python:3.13.18-slim-bookworm` (même tag dans le Dockerfile et le Jenkinsfile ; pas alpine : torch arrive en P2). Package `worker/kalivigie_worker`, `pyproject.toml`, deps P0 légères : `psycopg[binary]`, `httpx`, `pyyaml`. Dev : `pytest`, `ruff`.
- CLI : `python -m kalivigie_worker migrate | check | run`.
  - `check` : connexion DB OK et aucune migration en attente → code 0, sinon 1. Sert de healthcheck Docker.
  - `run` : applique les migrations puis boucle (planificateur minimal, tâche « heartbeat » qui logue toutes les 60 s) ; arrêt propre sur SIGTERM.
- Image : `docker build -f worker/Dockerfile .` (contexte = racine, pour embarquer `db/migrations` et `packs/`), utilisateur non root.
- Commande CI : `cd worker && pip install --require-hashes -r requirements-dev.txt && pip install --no-deps -e . && ruff check . && pytest` avec `DATABASE_URL` vers un Postgres jetable (pgvector).

## App

- SvelteKit + adapter-node, TypeScript, pnpm **9.14.2**, Node **22** (mêmes versions que kaliToeic). Accès DB par `postgres` (postgres.js), SQL brut, pas d'ORM qui possède le schéma (le schéma vient de `db/migrations`).
- `GET /healthz` → `200 {"status":"ok","db":true}` si `select 1` passe, sinon `503 {"status":"error","db":false}`.
- Page `/` minimale (nom du projet, état). Pas d'auth en P0.
- Commande CI : `cd app && pnpm install --frozen-lockfile && pnpm check && pnpm lint && pnpm test`.
- Image : `app/Dockerfile`, contexte `app/`, utilisateur non root, port 3000.

## Ports en dev (PC, tout sur 127.0.0.1)

- Postgres : **5435** (5432 et 5434 déjà pris).
- Miniflux : **8095**.
- App : **3010** (3000 pris par Open WebUI).

## Réseaux de la prod

- `internal` (interne, sans sortie) : db, miniflux, worker, app.
- `egress` (local, avec sortie Internet) : miniflux (flux RSS) et worker (OpenRouter, ntfy, SMTP).
- `nginx-reverse-proxy` (externe) : **l'app seule** (joignable par NPM, sortie vers Keycloak). Miniflux n'est pas exposé (pas de `BASE_URL`).
- En prod, `SESSION_SECRET` est obligatoire (`:?err`) ; Keycloak reste optionnel jusqu'en P6.

## Règles

- Dépôt **public** : aucun secret, aucune donnée personnelle, aucune adresse réelle. Valeurs de dev non sensibles uniquement.
- Versions d'images figées (pas de `latest` en dev ; `latest` accepté seulement dans deploy/prod où stack-sync épingle le tag).
- Commentaires et docs en français.
