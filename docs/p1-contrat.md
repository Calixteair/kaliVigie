# P1 — contrat commun (collecte)

Complète `docs/p0-contrat.md`. Objectif de P1 : la collecte tourne seule. Packs YAML → base + Miniflux ; Miniflux → table `articles` ; connecteurs (CISA KEV, EUR-Lex, JORF) → table `articles`.

## Migration

`db/migrations/0002_sources_connecteurs.sql` (déjà écrite) : `sources.type` (`rss` | `connecteur`), `sources.connecteur`, table `worker_state(cle, valeur jsonb, maj_le)`.

## Format des packs (`packs/<id>.yaml`)

```yaml
id: cyber                    # [a-z0-9_]+, = nom du fichier
nom: Cybersécurité
version: 1
description: Une phrase.
fenetre_jours: 14            # fenêtre de regroupement en sujets (P2)
exige_origine: false         # true en géopolitique : chaque source doit avoir `origine`
sources:
  - nom: CERT-FR, alertes
    url: https://www.cert.ssi.gouv.fr/alerte/feed/
    niveau: officiel         # officiel | référence | média | blog | communauté (accents tolérés)
    primaire: true           # défaut false
    origine: null            # texte libre, obligatoire si exige_origine
    langue: fr               # fr | en | autre code ISO 639-1
    groupe: null             # propriétaire ou groupe de média (indépendance des sources, P2)
    http_autorise: false     # true : accepte une URL http:// (défaut : https:// seulement)
  - nom: CISA KEV
    connecteur: cisa_kev     # cisa_kev | eurlex | jorf ; absent = flux RSS/Atom
    url: https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json
    niveau: officiel
    primaire: true
    langue: en
    parametres: {}           # propre au connecteur : eurlex `eurovoc` (identifiants entre guillemets) et `celex_prefixes` ; jorf `mots_cles` et `natures` ; cisa_kev aucun
entites:
  regex: ['CVE-\d{4}-\d{4,7}']
  liste: [Fortinet, Ivanti]
nouveau_si: [correctif publié, exploitation active]
urgent_si: "texte libre, interprété en P4"
```

Règles de validation (chargeur) : `id` unique et égal au nom du fichier ; URL en `https://` (ou `http://` avec `http_autorise: true`) ; clé inconnue refusée (source ou pack) ; `niveau` connu (normalisé sans accents : référence→reference, média→media, communauté→communaute) ; `connecteur` connu ; `origine` obligatoire si `exige_origine` ; une même URL peut figurer dans plusieurs packs, mais avec les mêmes attributs sur **tous** les champs (`nom`, `niveau`, `primaire`, `origine`, `langue`, `connecteur`, `parametres`, `groupe`, `http_autorise` ; sinon erreur) ; erreur claire qui cite fichier et source.

## Interfaces Python (package `kalivigie_worker`)

| Module | Propriétaire | Interface |
|---|---|---|
| `config.py` | lot sync | ajoute `miniflux_username`, `miniflux_password` (dev, si pas de clé API) et `packs_dir` (`PACKS_DIR`, défaut `<racine>/packs`, `/app/packs` dans l'image) |
| `packs.py` | lot sync | `@dataclass(frozen) SourceDef(nom, url, niveau, primaire, origine, langue, connecteur, parametres, groupe, http_autorise)`, `Pack(id, nom, version, description, fenetre_jours, exige_origine, sources, entites, nouveau_si, urgent_si, brut: dict)`, `load_packs(dir: Path) -> list[Pack]`, `PackError` |
| `miniflux.py` | lot sync | `MinifluxClient(base_url, api_key=None, username=None, password=None, timeout=20)` sur httpx : `categories()`, `create_category(title)`, `feeds()`, `create_feed(url, category_id, crawler=True) -> int`, `update_feed(feed_id, **champs)`, `entries(after_entry_id: int, limit: int = 100) -> list[dict]` (ordre `id` croissant, tous statuts), `MinifluxError` |
| `sync.py` | lot sync | `sync_packs(conn, packs, client: MinifluxClient | None) -> SyncReport` : upsert `packs`, `sources` (par URL), `pack_sources` ; source qui n'est plus dans aucun pack → `actif = false` (jamais supprimée) ; côté Miniflux : une catégorie par pack, un flux par source RSS active (`crawler=True` pour le texte complet), `sources.miniflux_feed_id` renseigné, flux d'une source inactive désactivé (`disabled=True`) ; idempotent |
| `canon.py` | lot ingestion | `canonical_url(url) -> str` (schéma et hôte en minuscules, retire fragment, `utm_*`, `fbclid`, `gclid`, `mc_cid`, `mc_eid`, `ref`, trie la requête, retire le `/` final sauf racine), `html_to_text(html) -> str` (stdlib, garde les paragraphes), `empreinte(titre, texte, url) -> str` (sha256 du titre + texte normalisés ; si texte < 200 caractères : sha256 de `canonical_url` + titre, pour ne pas fusionner deux textes vides) |
| `articles.py` | lot ingestion | `@dataclass ArticleIn(source_id, url, titre, contenu, publie_le, miniflux_entry_id=None, langue=None, html=True)`, `insert_article(conn, a) -> Literal["insere", "doublon_url", "ecarte"]` : URL canonisée ; URL déjà vue → `doublon_url` (rien écrit) ; même empreinte qu'un article existant → inséré avec `statut = 'ecarte'` ; sinon `nouveau` |
| `ingest.py` | lot ingestion | `ingest_miniflux(conn, client) -> IngestReport` : lit `entries(after=curseur)` par lots jusqu'à épuisement, curseur `worker_state['miniflux_curseur']` avancé après chaque lot commité, entrée d'un flux inconnu (pas de source avec ce `miniflux_feed_id`) ignorée et comptée |
| `connectors/` | lot connecteurs | `fetch(source: SourceDef, depuis: datetime | None, client: httpx.Client) -> list[ArticleIn]` (`source_id=0`, `html=False`), un module par connecteur, registre `CONNECTEURS` dans `connectors/__init__.py`, `run_connectors(conn, packs, client=None) -> RunReport` (état `worker_state['connecteur:<source_id>']`) ; détails dans `docs/connecteurs.md` |
| `__main__.py` | lot sync puis lot connecteurs | sous-commandes `sync`, `ingest`, `connectors` (code 1 si une source est en erreur) ; `run` enregistre : `sync_packs` au démarrage puis toutes les heures, `connectors` juste après le premier `sync_packs` (les sources connecteur existent alors en base) puis toutes les heures, `ingest_miniflux` toutes les 15 min |

## Évolutions après l'essai réel

- **Colonnes** : `sources.langue` (langue déclarée de la source, reprise par `articles.langue` à l'ingestion) et `articles.url_origine` (URL d'origine non canonisée, pour l'affichage ; `articles.url` sert à la déduplication).
- **Synchronisation** : délai de création d'un flux Miniflux porté à 120 s (le serveur récupère le flux à la création) ; rattachement des flux orphelins (flux Miniflux dont l'URL a été réécrite : rattaché à la source plutôt que recréé) ; correspondance par URL d'abord, puis par identifiant de flux.
- **Ingestion** : point de sauvegarde (curseur) après chaque entrée et non plus après chaque lot ; recouvrement de 200 entrées à la reprise ; au premier passage, filtre de 30 jours sur la date de publication ; rattachement tardif d'une entrée à sa source par `feed_url` quand le `feed_id` n'est pas encore connu.
- **Connecteurs** : analyse XML par `defusedxml` (pas de `xml.etree` sur du contenu externe).

## Variables d'environnement ajoutées

`MINIFLUX_USERNAME`, `MINIFLUX_PASSWORD` (dev seulement ; en prod `MINIFLUX_API_KEY`), `PACKS_DIR`.

## Règles

- Tests sans réseau : Miniflux et les API sont simulés (`httpx.MockTransport`). Les tests base de données suivent la convention P0 (schéma jetable, sautés sans `DATABASE_URL`).
- Fonctions < 30 lignes, types, erreurs explicites, `ruff` propre, dépendances ajoutées dans `pyproject.toml` **et** les deux fichiers verrouillés regénérés (`worker/README.md`).
- Une source qui échoue (flux mort, API en erreur) est loguée et n'arrête jamais le reste.
