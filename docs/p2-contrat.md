# P2 — contrat commun (analyse locale)

Complète `docs/p0-contrat.md` et `docs/p1-contrat.md`. Objectif de P2 : chaque article collecté reçoit un embedding et ses entités, puis il est rattaché à un **sujet** existant ou en crée un nouveau. Le calcul est local ; en **regroupement hybride**, un LLM (OpenRouter) tranche les cas ambigus (étape 4).

## Migration

`db/migrations/0003_regroupement.sql` (déjà écrite) :
- `articles.analyse_le` (NULL = à analyser) ;
- `articles.embedding_modele` (modèle de l'embedding : seuls ceux du modèle courant sont réutilisés) ;
- `articles.analyse_echecs` (échecs d'analyse) et la valeur `erreur` de `statut_article` ;
- `sujets.nb_articles`, `sujets.premiere_activite_le` et `sujets.derniere_activite_le` ;
- table `sujet_entites(sujet_id, type, valeur)`.

## Embeddings

- Dimension **384**, modèle multilingue (FR + EN). Défaut : `intfloat/multilingual-e5-small`. Une alternative ONNX plus légère est acceptée **si** elle produit des vecteurs de 384 dimensions de qualité comparable sur du FR et de l'EN ; elle doit être justifiée.
- Préfixe e5 : `passage: ` pour les articles.
- Texte encodé : titre + saut de ligne + début du contenu (environ 1 500 caractères ; le modèle tronque à 512 tokens). Un article au contenu vide est encodé sur son titre seul.
- Vecteurs **normalisés** (norme 1) : le cosinus devient un produit scalaire.
- Le modèle est **intégré à l'image** au build (aucun téléchargement au démarrage). En dev hors conteneur, il est mis en cache dans `EMBEDDING_CACHE` (vide = cache Hugging Face par défaut).
- Moteur retenu : ONNX Runtime, export fp32 `onnx/model.onnx` (470 Mo ; le VPS de prod n'a pas d'AVX-512 et le dépôt n'a pas de variante quantifiée AVX2), **épinglé** sur la révision `EMBEDDING_REVISION` (défaut `614241f6…`) avec vérification sha256 du modèle et du tokenizer au build.
- Encodage par lots de **4** (`TAILLE_LOT`) : un lot de 32 sur des textes longs dépasse la limite de 1,5 Go (OOM). Pic mesuré avec le modèle fp32 sur 300 articles, un seul CPU : 1,18 Go à 4, 1,34 Go à 8 (`docs/p2-reglage.md`, Performance, mesures antérieures sur le modèle quantifié).

## Entités

- **Fortes** (rattachement direct) :
  - motifs intégrés : `cve` (`CVE-\d{4}-\d{4,7}`, en majuscules), `celex` (`\b[1-9]\d{4}[A-Z]{1,2}\d{4}\b`), `nor` (`\b[A-Z]{4}\d{7}[A-Z]\b`) ;
  - les `entites.regex` des packs, de type `motif:<pack_id>`.
- **Termes** (faibles, serviront plus tard à la pertinence) : les correspondances avec les `entites.liste` des packs, insensibles à la casse et aux accents, en mots entiers.
- Une valeur d'entité de plus de 200 caractères (`MAX_VALEUR`) est **ignorée** (une troncature fabriquerait une fausse entité commune).
- Format stocké dans `articles.entites` : `{"forts": {"cve": ["CVE-2026-1234"], ...}, "termes": ["Fortinet", ...]}`, chaque liste triée et sans doublon.

## Regroupement (par article, dans l'ordre des id)

1. **Domaines** d'un article = les packs de sa source (`pack_sources`). Fenêtre = le plus grand `fenetre_jours` de ces packs. Les articles sont traités du plus ancien au plus récent (`coalesce(publie_le, collecte_le)`, plafonné à maintenant, puis id) ; cette date, et non `now()`, sert de référence à la fenêtre et aux dates d'activité (sinon un rattrapage d'archives chaîne des années d'articles). Une date de publication absente, postérieure de plus d'un jour à maintenant ou antérieure à 2000 est remplacée par la date de collecte.
2. **Candidats** : sujets `etat = 'actif'` qui partagent au moins un domaine et dont la fenêtre contient la date de l'article : `[premiere_activite_le - fenêtre, derniere_activite_le + fenêtre]` (bornée des deux côtés, pour un rattrapage non chronologique).
3. **Entités fortes** (sous réserve du juge, voir l'étape 4) : si l'article a de 1 à 2 entités fortes, il est rattaché à **tous** les candidats qui partagent l'une d'elles, avec un plafond de 3 sujets (2 au plus en pratique). Seuls `cve`, `celex` et `nor` rattachent ainsi : les motifs de packs (`motif:*`, « Claude Opus », « GPT-4 »…) nomment des produits cités partout, ils sont stockés mais ne rattachent pas seuls (constatation sur données réelles, voir `docs/p2-reglage.md`). Au-delà de 2 entités fortes (bulletin ou revue de presse multi-CVE : mesuré dans `docs/p2-reglage.md`, 5 fusionnait des sujets d'éditeurs différents), on n'utilise pas les entités pour rattacher, et l'article ne les ajoute pas à `sujet_entites`.
4. **Sinon, similarité et juge** (regroupement hybride) :
   - **Candidats** : les 3 meilleurs sujets par similarité. La similarité d'un sujet est le **maximum** entre le cosinus du centroïde et celui de son article le plus proche, tous deux **après retrait de la moyenne du corpus** (embeddings de la base et du lot ; `CENTRER_CORPUS=0` pour le cosinus brut). Le centre est stocké dans `worker_state` (`centre_corpus` : vecteur, nombre, modèle, date), recalculé au plus une fois par heure, sur les articles non `ecarte` dont l'embedding vient du modèle courant. Sous 100 embeddings, la moyenne n'est pas fiable : seules les entités fortes rattachent.
   - **Seuil haut** `SEUIL_AUTO` (défaut 1,0 = désactivé) : au-dessus, rattachement au meilleur candidat sans LLM.
   - **Seuil bas** `SEUIL_CANDIDAT` (défaut 0,5) : sous ce cosinus, un sujet n'est pas proposé. Aucun candidat : nouveau sujet.
   - **Entre les deux**, le **juge LLM** (`juge.py`) voit le titre et le début de l'article, et pour chaque candidat son titre et les titres de ses 3 articles les plus récents ; il répond `{"choix": <numéro ou null>, "raison": "..."}`. `null` : nouveau sujet.
   - **Entités fortes validées par le juge** (`JUGE_ENTITES`, défaut 1) : un rattachement par entité forte (étape 3) passe aussi par le juge, **sauf cas net** : le sujet n'a qu'une seule entité forte et l'article partage exactement celle-là (même CVE). Le juge choisit parmi les sujets liés ; `null` : nouveau sujet. Sans juge ou en cas d'erreur : rattachement direct comme avant (compté dans `replis`).
   - **Repli sans LLM** (clé absente, plafond de dépense atteint, erreur réseau ou JSON invalide après relance) : comme avant l'hybride, le candidat au centroïde le plus proche est retenu s'il dépasse `SEUIL_SIMILARITE` (défaut 0,72 ; surchargeable par pack avec `seuil_similarite`, le plus strict des packs de l'article l'emporte). Chaque article concerné est compté dans `replis` du rapport.
5. **Sinon, nouveau sujet** : titre = titre de l'article, domaines = ceux de l'article, centroïde = embedding de l'article.
6. **Rattachement** : ligne dans `sujet_articles`. Mise à jour du sujet :
   - centroïde = moyenne glissante renormalisée ;
   - `nb_articles + 1`, `derniere_activite_le = greatest(derniere_activite_le, date de l'article)` et `premiere_activite_le = least(...)` ;
   - domaines = union ;
   - `sujet_entites` complétée (sauf dans le cas « plus de 2 » ci-dessus).
   
   L'article passe en `statut = 'rattache'` et `analyse_le = now()`.
7. Les articles `ecarte` (doublons d'empreinte) reçoivent l'embedding et `analyse_le`, mais **ne sont pas** rattachés.
8. **Mise en sommeil** : un sujet `actif` dont `derniere_activite_le` dépasse la fenêtre de tous ses domaines passe en `dormant`. Rien ne s'endort tant qu'il reste des articles à analyser (`analyse_le is null`) : pendant un rattrapage, les dates de référence sont anciennes.

### Transactions, concurrence, échecs

- Le choix des candidats et le verdict du juge LLM se font **avant** la transaction. Celle-ci ne couvre que les écritures (`sujet_articles`, `sujets`, `sujet_entites`, `articles`) : un retour arrière ne fait pas repayer le juge.
- Un seul passage d'analyse à la fois : `pg_try_advisory_lock` (clé fixe), le second passage sort sans rien faire. En plus, l'`update` de l'article porte `where id = %s and analyse_le is null returning id` : sans ligne retournée, l'article est abandonné sans rien écrire (compté dans `abandonnes`).
- Une erreur sur un article est logguée et comptée (`erreurs`), sans bloquer le lot. Elle incrémente `articles.analyse_echecs` dans une transaction séparée ; au 3e échec, l'article est marqué analysé avec le statut `erreur` et ne bloque plus la file. La boucle ne s'arrête que si un lot n'a ni analysé ni échoué d'article.
- Un passage `analyse` a un budget de temps (`ANALYSE_BUDGET_SECONDES`, défaut 600) ; l'arrêt du planificateur et ce budget sont testés entre les lots et entre les articles. Si le client LLM est `ferme`, le reste du passage se replie sur le seuil local, sans appel ni log par article.

## Interfaces Python

| Module | Propriétaire | Interface |
|---|---|---|
| `embeddings.py` | lot embeddings | `texte_article(titre, contenu) -> str` ; `Embedder(modele, cache_dir=None)`, chargement paresseux, `encode_passages(textes: list[str]) -> list[list[float]]` (normalisés, 384, encodage par lots) ; `FakeEmbedder` déterministe pour les tests (hash → vecteur normalisé) |
| `entites.py` | lot embeddings | `@dataclass(frozen) Entites(forts: dict[str, tuple[str, ...]], termes: tuple[str, ...])`, `.to_json()`, `nb_forts()` ; `Extracteur(packs)` (motifs compilés une fois), `.extraire(titre, texte, pack_ids: set[str]) -> Entites` (seuls les motifs et listes des packs de l'article) |
| `sujets.py` | lot regroupement | `regrouper(conn, embedder, extracteur, packs, seuil, limite=200, centrer=False, arbitrage=None, modele="", arret=...)` (réutilise `articles.embedding` s'il existe ; `Arbitrage(juge, seuil_candidat, seuil_auto, juge_entites, ferme)`) ; `reinitialiser(conn)` (dev ; refuse si `votes`, `feedback` ou `notifications` ne sont pas vides, ou si une analyse tient le verrou)  -> RegroupementReport(analyses, rattaches, nouveaux_sujets, ecartes, erreurs, juges, auto, replis)` ; `mettre_en_sommeil(conn, packs) -> int` |
| `config.py` | lot regroupement | `EMBEDDING_MODEL` (défaut ci-dessus), `EMBEDDING_CACHE` (`/app/models` dans l'image via le Dockerfile ; sinon absent, donc cache par défaut de Hugging Face), `SEUIL_SIMILARITE` (float, entre 0 et 1), `SEUIL_CANDIDAT`, `SEUIL_AUTO` (0 à 1) avec `SEUIL_CANDIDAT <= SEUIL_SIMILARITE <= SEUIL_AUTO` ; `CENTRER_CORPUS=0` est refusé si `SEUIL_CANDIDAT < 0,7` (cosinus bruts tassés à 0,80-0,87 : tout irait au juge) ; `ANALYSE_BUDGET_SECONDES` ; `KALIVIGIE_DEV` (autorise `--reinitialiser`, absent de la prod), `LLM_MODELE_JUGE`, `LLM_BUDGET_MENSUEL_USD` (défaut 10), `OPENROUTER_API_KEY` |
| `llm.py` | lot hybride | `LlmClient(conn, api_key, budget_mensuel_usd)`, `.appeler_json(Appel(tache, modele, article_id, sujet_id), messages, valider)` : sortie JSON validée (une relance si invalide), relances 429/5xx, `provider.data_collection = deny`, chaque appel journalisé dans `llm_calls`, `BudgetDepasse` au-delà du plafond du mois, `LlmDesactive` sans clé ; socle de P3/P4 |
| `juge.py` | lot hybride | `juger(client, article, candidats, modele) -> int \| None` (position du candidat retenu, 0 à 2, ou None) |
| `__main__.py` | lot regroupement | sous-commande `analyse [--limite N]` et `analyse --reinitialiser --oui` (dev, exige `KALIVIGIE_DEV=1` ; vide sujets et `sujet_entites`, remet `analyse_le` à NULL et `rattache` à `nouveau`, garde embeddings et entités) ; dans `run`, tâche `analyse` toutes les 5 min (lots de 200 jusqu'à épuisement, plafond par passage) et `sommeil` toutes les heures |

## Règles

- Tests sans réseau ni modèle réel (`FakeEmbedder`), sauf **un** test marqué `@pytest.mark.modele`, sauté par défaut, qui charge le vrai modèle.
- Le worker reste sous 1 cœur et 1,5 Go (limites de la prod) : mesurer la mémoire avec le modèle chargé et la vitesse (articles par seconde).
- Fonctions de moins de 30 lignes, `ruff` propre, dépendances verrouillées avec hashes (`worker/README.md`).
