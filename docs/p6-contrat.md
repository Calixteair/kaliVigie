# P6 — contrat commun (interface SvelteKit)

Complète les contrats P0 à P4. L'interface reproduit le **prototype validé** (`prototype/`) et respecte **`DESIGN.md`** et **`PRODUCT.md`** ; le brief est dans `docs/p6-brief.md`. Types partagés : `app/src/lib/types.ts` (fait foi).

## Base

- `db/migrations/0006_interface.sql` : `users.derniere_visite_le`, `users.visite_precedente_le`, `users.est_admin`, `users.session_epoch`, table `vues`.
- Tri : `feedback` (`lu`, `plus_tard`, `archive`) et `votes` (−1/+1). « Pas intéressé » = `feedback` `archive` **et** `votes` −1. « Annuler » retire la dernière décision (et le vote associé).
- Statut d'un sujet pour l'utilisateur : `pas_interesse` si `archive`, sinon `plus_tard`, sinon `lu`, sinon `a_trier`.
- Inventaire : en V0, l'interface lit et écrit l'inventaire **global** (`inventaire.user_id IS NULL`), le même que le worker. Mêmes validations que le CLI (`worker/kalivigie_worker/inventaire.py`) : 3 à 100 caractères, alias de 3 caractères minimum.
- L'app se connecte avec le rôle `kalivigie_app` (lecture et écriture des données, pas de DDL).

## Niveaux et visibilité

- Domaines de l'utilisateur : `user_packs` ; un pack sans ligne vaut `NIVEAU_PAR_DEFAUT` (`important`) et actif. Domaine inactif : ses sujets n'apparaissent pas.
- Seuils (variables d'environnement de l'app, mêmes valeurs que le worker) : `SEUIL_IMPORTANT` (0,4), `SEUIL_MAJEUR` (0,7). `tout` montre tout sujet actif ; `important` exige `importance >= SEUIL_IMPORTANT` ou urgent ; `majeur` exige `importance >= SEUIL_MAJEUR` ou urgent.
- Urgent = `sujets.urgent_criticite` ou (sans criticité) une ligne `sujet_articles.urgent` vraie.
- Revendication non confirmée : présente dans `criticite_raisons` (« Revendication non confirmée »).

## Routes

| Route | Rôle |
|---|---|
| `/` | Flux. Filtres et tri dans la requête (`?d=cyber,ia&f=verte&u=1&c=1&uc=1&cr=critique&p=7j&st=lu&src=12,14&o=OSINT&v=1&cv=1&t=recent`, sérialisation par `filtresDepuisUrl` / `filtresVersUrl` dans `app/src/lib/filtres.ts`) ; sujet ouvert : `?s=<id>`. Le flux **ignore `q`** : la recherche passe uniquement par `/api/recherche` (`Filtres.q` ne sert qu'à elle). Actions : `?/trier` (`sujet`, `action` = lu / plus_tard / pas_interesse), `?/annuler` (`sujet`), `?/vueEnregistrer` (`nom`, `filtres` JSON), `?/vueRenommer` (`id`, `nom`), `?/vueSupprimer` (`id`). |
| `/api/sujets/[id]` | `GET` → `SujetDetail` (JSON), pour mettre à jour le détail sans recharger (`j`/`k`). |
| `/api/recherche` | `GET ?q=&...filtres` → `ResultatRecherche[]` (20 au plus), plein texte (`articles.tsv`, titre et résumé des sujets), insensible aux accents (`unaccent` si disponible, sinon normalisation côté requête). |
| `/reglages` | Domaines (actif, niveau) et inventaire. Actions : `?/domaine` (`pack`, `actif`, `niveau`), `?/inventaireAjouter` (`produit`, `alias`), `?/inventaireRetirer` (`id`) : ces deux dernières exigent le rôle `admin` (403 sinon). |
| `/auth/login`, `/auth/callback`, `/auth/logout` | OIDC Keycloak (code + PKCE), comme kaliToeic. |
| `/healthz` | Existant, public. |

Toutes les routes sauf `/healthz`, `/auth/*` et `/_app/immutable/`, `/_app/version.json`, `/_app/env.js` exigent une session. `DEV_AUTH_BYPASS=1` (refusé si `NODE_ENV=production` ou si l'hôte de `ORIGIN` n'est pas `localhost` / `127.0.0.1`) connecte l'utilisateur local `dev`, administrateur.

Les actions de formulaire, hors `use:enhance` (en-tête `x-sveltekit-action` absent), répondent par une redirection 303 vers la page d'origine (filtres et `?s=` conservés, clés `/…` retirées) ; avec `use:enhance`, le résultat est renvoyé tel quel.

## Accès (rôles Keycloak)

- Rôle client `utilisateur` (client `kalivigie`) requis pour se connecter (403 au callback sinon, aucun utilisateur créé) ; rôle client `admin` pour modifier l'inventaire, qui est global. Les rôles viennent du jeton d'identité (`resource_access.kalivigie.roles`) et sont relus à chaque connexion (`users.est_admin`).
- `locals.user` : `{ id, oidcSub, nom, admin }`. `app/src/routes/+layout.server.ts` expose `data.user = { nom, admin }` à l'interface (pour masquer les formulaires d'inventaire aux non-admins).
- Session : cookie signé `{ id, oidcSub, epoch, ia, exp }`, vérifié dans `handle` contre `users.session_epoch` (cache de 60 s) ; la déconnexion incrémente l'epoch. 14 jours glissants, 30 jours au plus.
- En-têtes sur toute réponse : `X-Content-Type-Options`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`, `Permissions-Policy`, CSP (`kit.csp`, `vite.config.ts`) ; `Cache-Control: private, no-store` avec une session.

## Répartition

| Lot | Possède |
|---|---|
| Données | `db/migrations/0006_interface.sql` (ajustements), `app/src/lib/server/donnees/*`, `app/src/lib/filtres.ts`, `app/src/routes/**/+page.server.ts`, `app/src/routes/api/**`, leurs tests |
| Auth | `app/src/lib/server/auth/*`, `app/src/hooks.server.ts`, `app/src/routes/auth/**`, `app/src/app.d.ts`, `app/src/env.ts`, `app/src/lib/server/env.ts`, leurs tests, variables dans `compose.yaml` / `deploy/prod/*` / `.env.example` |
| Interface | `app/src/routes/**/+page.svelte`, `+layout.svelte`, `app/src/lib/composants/*`, `app/src/lib/client/*` (clavier, gestes, annuler), `app/src/lib/styles/*`, `app/static/*` (polices, manifeste PWA, icônes), `app/src/service-worker.ts`, `app/src/app.html` |

`app/src/lib/types.ts` est fixé ; toute évolution se signale au coordinateur.

## Règles

- Dépôt public : aucun secret. Aucun texte d'article dans les logs.
- Requêtes SQL paramétrées uniquement (postgres.js, gabarits étiquetés) ; pagination (50 sujets par page, chargement progressif).
- Pas de `any`, fonctions < 30 lignes, erreurs gérées, `pnpm check`, `pnpm lint`, `pnpm test` verts.
