// CI/CD de kaliVigie, exécutée par Jenkins (jenkins.calixteair.fr) avec la bibliothèque partagée
// calixteair (dépôt jenkins-lib) : worker (ruff, pytest), app (pnpm : check, lint, tests),
// gitleaks et Snyk, images worker et app + Trivy, publication sur Harbor.
//
//   PR               → tout est testé et construit, rien n'est publié
//   main             → images worker-sha-<commit> et app-sha-<commit> (+ worker-latest, app-latest),
//                      sans déploiement
//   tag vX.Y.Z signé → images vX.Y.Z-worker et vX.Y.Z-app (immuables), puis déploiement : le VPS
//                      (stack-sync) vérifie la signature du tag, épingle les images et installe
//                      deploy/prod/ (compose, agent.hcl)
@Library('calixteair@v1') _

// Même version de pnpm que app/Dockerfile (pas de champ packageManager), activée par corepack
// dans /tmp : l'agent n'est pas root
String pnpm = 'mkdir -p /tmp/bin && corepack enable --install-directory /tmp/bin && export PATH=/tmp/bin:$PATH' +
  ' && corepack prepare pnpm@9.14.2 --activate'
String nodeImage = 'node:22.23.4-bookworm-slim'
String nodeArgs = '-e HOME=/tmp -e COREPACK_HOME=/tmp/corepack -e npm_config_store_dir=/tmp/pnpm-store -e CI=1'

// Postgres jetable du build (pgvector), sans mot de passe (trust)
Map postgres = [name: 'postgres', image: 'pgvector/pgvector:0.8.0-pg16',
  env: [POSTGRES_USER: 'kalivigie', POSTGRES_DB: 'kalivigie_test', POSTGRES_HOST_AUTH_METHOD: 'trust'],
  health: 'pg_isready -U kalivigie -d kalivigie_test']

standardPipeline(
  test: [
    // Worker : ruff et pytest (les tests appliquent le vrai db/migrations sur la base jetable)
    [image: 'python:3.13.18-slim-bookworm',
     args: '-e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 -e PIP_CACHE_DIR=/tmp/pip -e PIP_USER=1 -e PATH=/tmp/.local/bin:/usr/local/bin:/usr/bin:/bin' +
       ' -e DATABASE_URL=postgres://kalivigie@postgres:5432/kalivigie_test',
     command: "cd worker && pip install --require-hashes -r requirements-dev.txt && pip install --no-deps -e . && ruff check . && pytest",
     services: [postgres]],
    // App : svelte-check, lint, tests
    [image: nodeImage,
     args: nodeArgs + ' -e DATABASE_URL=postgres://kalivigie@postgres:5432/kalivigie_test',
     command: "${pnpm} && cd app && pnpm install --frozen-lockfile && pnpm check && pnpm lint && pnpm test",
     services: [postgres]],
  ],
  snyk: [deps: '--all-projects'],
  registry: [url: 'registry.calixteair.fr/kalivigie', bao: 'cicd/harbor/kalivigie'],
  images: [
    // Contexte = racine : l'image worker embarque db/migrations et packs/
    [name: 'kalivigie', tagPrefix: 'worker', context: '.', dockerfile: 'worker/Dockerfile'],
    [name: 'kalivigie', tagPrefix: 'app', context: 'app', dockerfile: 'app/Dockerfile'],
  ],
  // torch arrivera dans le worker : builds lourds sérialisés
  heavy: true,
  signedReleases: true,
  deploy: [stack: 'kalivigie', url: 'https://vigie.calixteair.fr/healthz'],
)
