# Production kaliVigie (vigie.calixteair.fr)

Rien n'est déployé en P0 : ces fichiers sont posés d'avance. Le déploiement se fait par un tag `vX.Y.Z` signé, comme kaliToeic : stack-sync épingle les images, installe `compose.yaml` et `agent.hcl`, puis relance par `bao-deploy.sh kalivigie`.

## À faire côté VPS, une seule fois

La procédure exacte (accès au VPS, élévation de droits, source du token OpenBao, chemins) vit dans le dépôt d'infra privé ; ce dépôt public n'en donne que le principe.

1. **Politique stack-sync** : ajouter la politique de la stack `kalivigie` dans le dépôt d'infra privé. Images à autoriser :
   - `registry.calixteair.fr/kalivigie/kalivigie` (tags `vX.Y.Z-worker` et `vX.Y.Z-app`)
   - `pgvector/pgvector:0.8.0-pg16`
   - `miniflux/miniflux:2.3.6`

   Réseaux : `internal`, `egress` (créé par la stack) et `nginx-reverse-proxy` (externe, app seule).
2. **Secrets** : lancer `setup-bao.sh` sur le VPS en root, token root OpenBao sur stdin. Il crée les secrets Postgres (dont `APP_DB_PASSWORD`), Miniflux, l'app et l'AppRole `kalivigie-prod`. Les clés de service (`MINIFLUX_API_KEY`, `OPENROUTER_API_KEY`, `NVD_API_KEY` (optionnelle : clé NVD, 50 requêtes par 30 s au lieu de 5), ntfy, SMTP, Keycloak) se posent ensuite avec `setup-bao.sh set NOM`. `MINIFLUX_API_KEY` reste vide tant que l'étape 6 n'est pas faite : le worker synchronise alors les packs dans sa base mais ne parle pas à Miniflux.
3. **Harbor** : projet `kalivigie` et identifiants dans `cicd/harbor/kalivigie`.
4. **Rôles Postgres** : après le premier démarrage de `kalivigie-db`, créer dans l'instance (mots de passe = `MINIFLUX_DB_PASSWORD` et `APP_DB_PASSWORD` d'OpenBao, jamais écrits en clair) :
   ```sql
   create role miniflux login password '...';
   create database miniflux owner miniflux;
   create role kalivigie_app login password '...' nosuperuser nocreatedb nocreaterole;
   ```
   Relancer `kalivigie-miniflux`. Les droits de `kalivigie_app` (données seulement, aucun DDL) sont accordés par `0001_init.sql` si le rôle existe ; si le rôle est créé après le premier démarrage du worker, rejouer le bloc `do` final de ce fichier à la main.
5. **Reverse proxy** : hôte `vigie.calixteair.fr` vers `kalivigie-app:3000`, certificat TLS. Miniflux n'est pas exposé.
6. **Clé API Miniflux** (après le premier démarrage de `kalivigie-miniflux`, qui n'est pas exposé) : se connecter à son interface par un tunnel SSH vers le conteneur (compte `MINIFLUX_ADMIN_USERNAME` / `MINIFLUX_ADMIN_PASSWORD` d'OpenBao), Réglages > Clés d'API > Créer une nouvelle clé d'API, puis la poser avec `setup-bao.sh set MINIFLUX_API_KEY` (saisie masquée) et relancer la stack par `bao-deploy.sh kalivigie` pour que l'agent la rende. Le worker crée alors les catégories et les flux des packs à son démarrage, puis toutes les heures.
7. **Sauvegarde** : le volume `kalivigie_db_data` (kaliVigie et Miniflux dans la même instance) doit rester couvert par `vps-backup.sh`.
8. **Migrations** : le worker applique `db/migrations` à son démarrage.
