# kaliVigie — app

PWA SvelteKit (Svelte 5, TypeScript strict, adapter-node). En P0 : page d'état et `GET /healthz`.
Accès base par `postgres` (SQL brut) ; le schéma vient de `db/migrations`, appliqué par le worker.

## Développement

```sh
pnpm install
DATABASE_URL=postgres://... pnpm dev   # ou un .env local (ignoré par git)
pnpm check && pnpm lint && pnpm test
```

Variables : `DATABASE_URL` (obligatoire), `ORIGIN` (obligatoire en conteneur) ;
`KEYCLOAK_*` et `SESSION_SECRET` optionnelles (P6) ; si fournis : `SESSION_SECRET` d'au moins
32 caractères, `KEYCLOAK_CLIENT_SECRET` non vide.

L'app se connecte avec le rôle non privilégié `kalivigie_app` (géré par l'infra) : aucun DDL,
le schéma est appliqué par le worker. Le pool est fermé proprement sur SIGTERM/SIGINT.

## Image

```sh
docker build -t kalivigie-app app
docker run --rm -p 3000:3000 -e DATABASE_URL=... -e ORIGIN=http://localhost:3000 kalivigie-app
```

`/healthz` : `200 {"status":"ok","db":true}` ou `503 {"status":"error","db":false}`.
