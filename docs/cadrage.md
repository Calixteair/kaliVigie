# kaliVigie — cadrage V0

Veille multi-domaines personnelle : un flux de **sujets** (pas d'articles) dédoublonnés, résumés en français, chaque phrase sourcée et vérifiée, avec un score de fiabilité qui s'explique.

Décisions du 2026-12-07.

## 1. Objectif et critères de réussite

Remplacer la veille actuelle sur 4 domaines.

La V0 est validée si, après 2 semaines d'usage réel :

- le digest est ouvert au moins 5 jours sur 7 ;
- 100 % des phrases des résumés portent une citation vérifiée (sinon le résumé est rejeté) ;
- moins de 10 % de doublons ressentis (deux cartes pour un même sujet) ;
- coût LLM inférieur à 5 €/mois (mesuré par OpenRouter) ;
- aucun incident VPS (CPU, disque).

## 2. Périmètre

| Dans la V0 | Hors V0 |
|---|---|
| 4 domaines : Cyber, IA (dont sécurité de l'IA), Géopolitique et conflits, Réglementation FR/UE | Autres domaines (tech, finance, crypto, avancées majeures…) |
| 1 compte utilisateur | Autres utilisateurs, création de pack assistée |
| Collecte, regroupement en sujets, détection du nouveau, fiabilité, résumés sourcés | Connecteurs de cours (finance, crypto) |
| PWA : cartes de sujets, filtres et niveau par domaine, 👍/👎/lu/plus tard | Cible de partage Android |
| Digest du matin par **mail et ntfy**, alerte ntfy si urgent | Export vers un vault, partage entre utilisateurs |
| Recherche plein texte basique | Croisement avec l'inventaire du VPS (Trivy), prévu en V0.5 |
| Relecture anti-biais (géopolitique 100 %, autres 5 %) | Bouton « signaler un biais » |
| Banc d'essai des modèles | Vue « articles bruts » (volontairement absente) |

## 3. Architecture

```
Miniflux ──API──► worker (Python) ──► Postgres + pgvector ◄── PWA SvelteKit (OIDC)
   │                 │   ├ embeddings locaux                       │
 flux RSS            │   ├ regroupement / nouveau / fiabilité       ├ digest mail (SMTP)
                     │   └ OpenRouter (tri, résumé, relecture)       └ ntfy (digest + urgent)
              connecteurs : CISA KEV, EUR-Lex, JORF
```

| Composant | Choix | Pourquoi |
|---|---|---|
| Collecte | Miniflux, texte complet activé | gère flux, extraction du texte et API |
| Worker | Python 3.13 : sentence-transformers, httpx, psycopg, planificateur intégré | écosystème embeddings/NLP |
| Embeddings | `multilingual-e5-small` sur CPU | FR et EN, ~120 M paramètres |
| Base | Postgres 16 + pgvector | vecteurs, plein texte et données au même endroit |
| LLM | OpenRouter, modèle défini **par tâche** dans la config, `data_collection: deny` | changer de modèle sans toucher au code |
| Front | PWA SvelteKit | installable sur mobile |
| Auth | OIDC (Keycloak existant) | pas d'auth maison |
| Secrets | gestionnaire de secrets du VPS, jamais dans le dépôt | dépôt public |
| Sauvegarde | volume Postgres + config Miniflux dans la sauvegarde du VPS | règle de couverture |

## 4. Packs de domaine

Un fichier YAML par domaine dans `packs/`, versionné.

```yaml
id: cyber
nom: Cybersécurité
sources:
  - url: https://www.cert.ssi.gouv.fr/feed/
    niveau: officiel        # officiel | référence | média | blog | communauté
    primaire: true
  - url: https://www.bleepingcomputer.com/feed/
    niveau: média
entites:
  regex: ['CVE-\d{4}-\d{4,7}']
  liste: [Fortinet, Ivanti, Microsoft Exchange, OpenSSH, Kubernetes]
nouveau_si: [correctif publié, exploitation active, ajout KEV, PoC publique, nouvelle source primaire]
fenetre_jours: 14
urgent_si: "ajout KEV OU exploitation active + produit de la liste"
```

Géopolitique : champ `origine` par source (officiel RU, officiel UA, agence, OSINT…) pour afficher « affirmé par X » ou « confirmé par plusieurs sources indépendantes ».

## 5. Pipeline et règles V0 (réglables)

1. **Collecte** : Miniflux toutes les 30 min ; le worker lit les nouveautés toutes les 15 min ; connecteurs toutes les heures.
2. **Pré-filtre local** : embedding + entités ; un article sans lien avec un pack actif est mis de côté.
3. **Regroupement** : rejoint un sujet s'il partage une entité forte (CVE, n° de texte) ou si la similarité cosinus dépasse 0,82 dans la fenêtre du pack ; sinon nouveau sujet.
4. **Nouveau ou redite** : modèle de tri → JSON `{apporte, quoi, urgent}`.
5. **Fiabilité** (règles) : niveau de la meilleure source, nombre de sources indépendantes (domaines distincts, sans reprise d'agence), source primaire, contradiction signalée → 🟢🟡🔴 avec raisons.
6. **Résumé** : seulement si le sujet atteint un seuil utilisateur **et** qu'il y a du nouveau. Sortie JSON `[{phrase, article_id, citation}]` ; le worker vérifie que chaque citation est dans le texte de l'article, mot pour mot (suite de mots identique, seules la casse, la ponctuation et les espaces sont tolérés ; pas de seuil flou). Deux couches de fidélité contrôlent ensuite que la citation soutient la phrase : (1) gratuite, nombres, années et identifiants (ce qui ne se traduit pas) de la phrase présents dans la citation ; (2) un juge d'une autre famille (`LLM_MODELE_FIDELITE`) relit les paires (phrase, citation) en un appel, avec pour indice les noms propres de la phrase absents de la citation (une traduction est fidèle, le juge décide). Une seule relance pour toutes les fautes, puis les phrases encore fautives sont **retirées** (mieux vaut un résumé plus court que faux) ; juge indisponible → couche 1 seule, résumé marqué non contrôlé.
7. **Relecture** par un modèle d'une autre famille (géopolitique 100 %, autres 5 %) ; problème → avertissement sur la carte + journal.
8. **Pertinence et diffusion** : correspondance au pack + proximité avec les 👍 − pénalité 👎, comparée au seuil du niveau (Tout / Important / Majeur). Digest à 7 h (mail + ntfy), ntfy immédiat si urgent.

## 6. Données

`users`, `packs`, `user_packs` (niveau par domaine), `sources`, `articles` (texte, embedding, entités), `sujets` (résumé, fiabilité + raisons, importance, état), `sujet_articles`, `evenements_sujet` (historique du nouveau), `feedback`, `llm_calls` (tâche, modèle, tokens, coût, latence).

## 7. Budget et garde-fous

- Plafond OpenRouter : 10 $/mois (OpenRouter facture en dollars, `LLM_BUDGET_MENSUEL_USD`) ; au-delà de 80 %, résumés limités au niveau « Majeur ».
- Limites conteneurs : worker 1 cœur / 1,5 Go, Postgres 1 Go (à ajuster).
- Conservation : texte complet 90 jours, sujets et résumés indéfiniment.

## 8. Banc d'essai des modèles

- 50 sujets réels de la première semaine de collecte.
- Tri : 3 modèles bon marché. Résumé : 3-4 modèles (Mistral Small, Gemini Flash, Haiku 5.5…).
- Mesures : taux de citations vérifiées, accord avec un jugement humain sur 20 cas, français, coût.
- Sortie : configuration modèle par tâche figée pour la V0.
- Pas de modèle chinois pour les résumés de géopolitique.

## 9. Dépôt public : règles

- Aucun secret, aucune donnée personnelle, aucune adresse mail réelle dans le dépôt.
- Config d'instance (`.env`, utilisateurs, destinataires) hors dépôt ; un `.env.example` documente les variables.
- Les packs sont publics (sources et règles, rien de personnel).
