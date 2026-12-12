# kalivigie_worker

Worker Python de kaliVigie : migrations SQL, planificateur, collecte (à partir de P1).

## Commandes

```
python -m kalivigie_worker migrate   # applique db/migrations/NNNN_*.sql
python -m kalivigie_worker check     # code 0 si DB joignable et aucune migration en attente
python -m kalivigie_worker sync      # packs/*.yaml -> base, puis Miniflux (catégories, flux) s'il est configuré
python -m kalivigie_worker ingest    # entrées Miniflux -> table articles (Miniflux obligatoire)
python -m kalivigie_worker connectors  # connecteurs (CISA KEV, EUR-Lex, JORF) -> table articles
python -m kalivigie_worker run       # migrate puis boucle du planificateur :
                                     #   sync_packs au démarrage puis toutes les heures,
                                     #   connectors juste après, puis toutes les heures,
                                     #   ingest_miniflux toutes les 15 min, heartbeat 60 s
```

`sync` est idempotent : une source retirée des packs est désactivée (jamais supprimée) et son flux
Miniflux désactivé ; un flux refusé par Miniflux est logué sans arrêter les autres (code retour 1).
Les sources `connecteur` ne vivent qu'en base.

`connectors` exécute les connecteurs (CISA KEV, EUR-Lex, JORF ; voir `docs/connecteurs.md`) pour les
sources `connecteur` actives en base (donc après un `sync`) et insère les articles ; code retour 1 si une
source est en erreur. Dans `run`, la tâche tourne toutes les heures, juste après le premier `sync_packs`.
Chaque source a une échéance totale (`parametres.echeance_secondes`, défaut 300 s), toutes les réponses
sont lues avec une taille bornée (20 Mo) et le XML passe par `defusedxml` (DTD refusées). Un élément
fautif est ignoré et compté (`ignores`) sans bloquer la source.

## Variables d'environnement

`DATABASE_URL` (obligatoire), `LOG_LEVEL` (défaut `INFO`), `MIGRATIONS_DIR` (défaut
`db/migrations` à la racine du dépôt ; `/app/db/migrations` dans l'image). Les autres variables
(OpenRouter, ntfy, SMTP) sont optionnelles : voir `docs/p0-contrat.md`.

Miniflux (P1) : `MINIFLUX_URL` avec `MINIFLUX_API_KEY` (prod) ou, en dev, `MINIFLUX_USERNAME` et
`MINIFLUX_PASSWORD`. Sans ces variables, `sync` ne touche que la base et la tâche d'ingestion se
contente de loguer. `PACKS_DIR` : dossier des packs (défaut `packs/` à la racine, `/app/packs` dans
l'image). Les identifiants ne figurent jamais dans les logs ni dans `repr(Config)`.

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

## Embeddings (P2)

Moteur : ONNX Runtime + `tokenizers` + `huggingface_hub` (pas de torch ni de sentence-transformers) sur
`intfloat/multilingual-e5-small` (export ONNX officiel du dépôt, 384 dimensions, préfixe `passage: `).
Tout vient de PyPI : aucun index supplémentaire, les fichiers verrouillés se regénèrent comme
ci-dessus. Le modèle est l'export ONNX **fp32** (`onnx/model.onnx`, 470 Mo, plus `tokenizer.json`, 17 Mo) :
le dépôt n'a pas de variante quantifiée AVX2, et la seule quantifiée (`model_qint8_avx512_vnni.onnx`)
vise l'AVX-512, absent du VPS de prod (EPYC Rome). L'étiquette stockée dans `articles.embedding_modele`
nomme le fichier : changer de fichier fait recalculer les embeddings.

Variables : `EMBEDDING_MODEL` (défaut ci-dessus), `EMBEDDING_REVISION` (commit du dépôt Hugging Face,
défaut `REVISION_DEFAUT` dans `embeddings.py`), `EMBEDDING_CACHE` (dossier du modèle ; `/app/models`
dans l'image, où `HF_HUB_OFFLINE=1` interdit tout téléchargement ; sans la variable, hors image, le cache
par défaut de Hugging Face). La révision est épinglée au
build comme à l'exécution (le mode hors ligne ne résout pas `main`) et le build vérifie le sha256 des
deux fichiers (ARG `EMBEDDING_SHA256_MODELE` et `EMBEDDING_SHA256_TOKENIZER`) : un écart fait
échouer le build. Changer de modèle : `docker build --build-arg EMBEDDING_MODEL=... --build-arg
EMBEDDING_REVISION=... --build-arg EMBEDDING_SHA256_MODELE=... --build-arg EMBEDDING_SHA256_TOKENIZER=...`
(empreintes dans la page du fichier sur Hugging Face, ou `curl -sIL` sur `/resolve/<révision>/<fichier>` :
en-tête `x-linked-etag`) ; pour les valeurs par défaut, `embeddings.py` et le Dockerfile doivent rester
identiques (un test le contrôle). En dev, le modèle (135 Mo) se télécharge au premier encodage. Le test
`pytest -m modele` charge le vrai modèle (sauté par défaut).

Mémoire et taille de lot : voir « Performance » dans `docs/p2-reglage.md`.

## Image

`docker build -f worker/Dockerfile .` depuis la racine du dépôt (embarque `db/migrations/` et
`packs/`, qui doivent exister). Utilisateur non root, healthcheck = `check`.
