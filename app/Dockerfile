# syntax=docker/dockerfile:1.7
# Image de l'app kaliVigie (SvelteKit, adapter-node). Contexte de build : app/.
# Trois étapes : dépendances de production seules, build complet, runtime minimal non root.

ARG NODE_VERSION=22.23.4-bookworm-slim
# À monter en même temps que pnpm-lock.yaml (lockfileVersion 9.0)
ARG PNPM_VERSION=9.14.2

FROM node:${NODE_VERSION} AS base
ARG PNPM_VERSION
ENV CI=1
WORKDIR /app
RUN corepack enable && corepack prepare "pnpm@${PNPM_VERSION}" --activate
COPY package.json pnpm-lock.yaml .npmrc ./

# adapter-node ne met dans build/ que le code ; les « dependencies » (postgres) restent dans node_modules.
FROM base AS prod-deps
RUN --mount=type=cache,id=pnpm,target=/root/.local/share/pnpm/store \
    pnpm install --prod --frozen-lockfile --ignore-scripts

FROM base AS build
RUN --mount=type=cache,id=pnpm,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile
COPY . .
# DATABASE_URL, seule obligatoire, reçoit ici une valeur factice absente de l'image :
# les variables sont relues au démarrage.
RUN DATABASE_URL=postgres://build.invalid/none pnpm build

FROM node:${NODE_VERSION} AS runtime
ARG GIT_REVISION=unknown
LABEL org.opencontainers.image.title="kalivigie-app" \
      org.opencontainers.image.revision="${GIT_REVISION}"

ENV NODE_ENV=production \
    HOST=0.0.0.0 \
    PORT=3000

# npm, npx et corepack de l'image de base ne servent pas au runtime (`node build`) : retirés,
# ils n'apportent que leurs CVE (ex. cross-spawn embarqué par npm, bloquant pour Trivy).
RUN groupadd --gid 10001 app \
 && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
           /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack

WORKDIR /app
COPY --from=prod-deps /app/node_modules ./node_modules
COPY --from=build /app/build ./build
COPY package.json ./

USER app
EXPOSE 3000

# Sonde sans outil ajouté à l'image : fetch de Node
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:' + (process.env.PORT || 3000) + '/healthz').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]

CMD ["node", "build"]
