# kaliVigie — roadmap V0

Principe : la collecte démarre le plus tôt possible, parce que le banc d'essai et les réglages ont besoin de données réelles. Le front avance en parallèle dès que le schéma est stable.

```
P0 Socle ─► P1 Collecte ─► P2 Analyse locale ─► P3 Banc d'essai + couche LLM ─► P4 Intelligence ─► P5 Diffusion ─► P7 Rodage
                                  └──────────────► P6 PWA (en parallèle de P3-P5) ──────────────────────────┘
```

## P0 — Socle
- Dépôt, licence, README, `.env.example`, `docker-compose.yml` (Postgres + pgvector, Miniflux, worker, front).
- Schéma SQL initial + migrations.
- CI : lint, tests, scan de secrets, Snyk.
- Déploiement VPS : secrets, réseau, limites de ressources, sous-domaine `vigie.`, sauvegarde couverte.

**Fini quand** : `docker compose up` local et VPS fonctionnent, base migrée, CI verte.

## P1 — Collecte
- 4 packs YAML (cyber, ia, geopolitique, reglementation) avec 10 à 20 sources chacun.
- Synchronisation packs → Miniflux (création des flux et catégories).
- Ingestion Miniflux → table `articles` (dédoublonnage par URL et empreinte du texte).
- Connecteurs : CISA KEV, EUR-Lex, JORF.

**Fini quand** : la collecte tourne seule sur le VPS ; volume quotidien mesuré par domaine.

## P2 — Analyse locale
- Embeddings `multilingual-e5-small`, extraction d'entités (regex + listes des packs).
- Pré-filtre par pack.
- Regroupement en sujets (entité forte ou similarité, fenêtre du pack).

**Fini quand** : contrôle manuel sur 100 articles, moins de 10 % de mauvais regroupements ; CPU du VPS acceptable.

## P3 — Couche LLM + banc d'essai
- Client OpenRouter : modèle par tâche en config, sorties JSON validées, journal `llm_calls`, plafond budget.
- Vérificateur de citations (correspondance approximative).
- Banc d'essai sur 50 sujets réels → choix des modèles.

**Fini quand** : configuration modèle par tâche figée, coût mesuré, rapport du banc d'essai dans `docs/`.

## P4 — Intelligence
- Nouveau ou redite, urgence.
- Score de fiabilité avec raisons.
- Résumé sourcé + vérification, relance, état « non vérifié ».
- Relecture anti-biais (géopolitique 100 %, autres 5 %).
- Score d'importance (niveaux Important / Majeur).

**Fini quand** : chaque sujet actif a un résumé 100 % vérifié ou un état explicite.

## P5 — Diffusion
- Pertinence par utilisateur (pack, niveau, 👍/👎).
- Digest du matin : mail HTML + ntfy.
- Alerte ntfy immédiate si urgent.

**Fini quand** : digest reçu chaque matin pendant 3 jours sans intervention.

## P6 — PWA (en parallèle de P3 à P5)
- SvelteKit, connexion OIDC.
- Flux de cartes : résumé, citations cliquables, pastille de fiabilité + raisons, « nouveau depuis ».
- Filtres et niveau par domaine, lu / plus tard / 👍 / 👎, recherche plein texte.
- Installable (manifest, service worker).

**Fini quand** : utilisable au quotidien sur téléphone et PC.

## P7 — Rodage (2 semaines)
- Usage réel, mesure des critères du cadrage, réglage des seuils.
- Bilan V0 et décision sur la suite.

## Après la V0 (V0.5 et plus)
- Croisement avec l'inventaire du VPS (scans Trivy).
- Comptes pour d'autres utilisateurs, création de pack assistée.
- Nouveaux domaines : tech, avancées majeures, finance, crypto (connecteurs de cours).
- Export vers un vault, partage entre utilisateurs, cible de partage Android, bouton « signaler un biais ».
