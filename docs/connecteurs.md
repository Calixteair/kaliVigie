# Connecteurs (P1)

Sources structurées lues directement par le worker (`worker/kalivigie_worker/connectors/`), sans compte ni clé. Chaque connecteur est une fonction `fetch(source, etat, client, echeance)` qui renvoie un `Resultat` (articles `ArticleIn` avec `source_id=0` et `html=False`, nouveau curseur `depuis`, `memoire`, nombre d'éléments `ignores`) ; le registre `CONNECTEURS` est dans `connectors/__init__.py`.

`run_connectors(conn, packs, client=None)` parcourt les sources `type='connecteur'` actives, retrouve leurs `parametres` par URL dans les packs, lit `worker_state['connecteur:<source_id>']` (`{"depuis": iso8601, "memoire": {...}}`, la mémoire est propre au connecteur), insère via `insert_article`, puis écrit le nouvel état dans la même transaction. Une source en erreur est loguée (et listée dans `RunReport.erreurs`), l'état n'avance pas, les autres sources continuent. `User-Agent: kaliVigie/0.1`, 1 s entre deux sources. Premier passage (`depuis=None`) : 30 derniers jours. L'état stocke l'heure de début du passage (JORF : la date de la dernière archive traitée), les chevauchements sont absorbés par la déduplication d'URL.

Garde-fous communs (`connectors/base.py`) :

- Un élément fautif (entrée JSON mal formée, XML invalide, date illisible, caractère NUL) est ignoré, loggué et compté (`RunReport.ignores`) ; la source continue.
- Échéance totale par source : 300 s par défaut, `parametres.echeance_secondes` pour la changer (les délais httpx ne bornent que chaque lecture).
- Toute réponse est lue par blocs, bornée à 20 Mo (octets décodés) et à l'échéance.
- Marge de fenêtre : KEV et JORF reculent de 3 jours (EUR-Lex de 7), un ajout tardif reste vu.

## CISA KEV

- Endpoint : `https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json` (catalogue complet, ~1,5 Mo).
- Un article par entrée dont `dateAdded` est dans la fenêtre (début moins 3 jours). URL = page NVD de la CVE ; titre `CVE-… : <vendeur> <produit>, <nom>` ; contenu : description, action requise, échéance, usage par rançongiciel.
- Pas de paramètres.

## Have I Been Pwned

- Endpoint : `https://haveibeenpwned.com/api/v3/breaches` (liste complète des fuites, ~1 Mo, publique, sans clé). `User-Agent: kaliVigie/0.1` (obligatoire chez HIBP, sans information personnelle).
- Un article par fuite dont `AddedDate` est dans la fenêtre (début moins 3 jours ; 30 jours au premier passage). Une fuite plus ancienne mais révisée dans la fenêtre (`ModifiedDate` postérieur à `AddedDate`) donne un article de mise à jour (« (mise à jour) » dans le titre), à l'URL `…/Breach/<Name>?maj=<date de révision>` pour être dédoublonné.
- Titre : `Fuite <Title> : <PwnCount, milliers séparés par une espace insécable> comptes (<3 premiers types de données, traduits si connus>)`. URL : `https://haveibeenpwned.com/Breach/<Name>`. Contenu : description (HTML nettoyé), types de données, date de la fuite, date d'ajout, domaine, fuite vérifiée ou non par HIBP.
- Les fuites `IsFabricated` et `IsSpamList` sont ignorées ; `IsSensitive` est gardée sans traitement particulier.
- Pas de paramètres. Le `groupe` de la source (« Have I Been Pwned ») est lu par `criticite.GROUPE_HIBP`.

## EUR-Lex

- Endpoint : SPARQL public Cellar, `https://publications.europa.eu/webapi/rdf/sparql` (POST, JSON). Testé réellement. Les flux RSS EUR-Lex ne sont pas retenus : l'URL `display-feed.rss` répond 404, et les flux personnalisés exigent un compte EUR-Lex.
- Filtrage serveur par concepts EuroVoc (`cdm:work_is_about_concept_eurovoc`), date du document >= début de fenêtre moins 7 jours (la date du document précède parfois sa mise en ligne ; la déduplication absorbe le recul), titre dans la langue de la source (`fr` ou `en`, défaut `fr`), 500 résultats max.
- Par défaut, seuls les actes dont le numéro CELEX commence par `3` (législation en vigueur : règlements, directives, décisions) sont gardés. Le reste (propositions `5…PC`, avis, concentrations) est du bruit pour une veille.
- Concepts par défaut : 3030 intelligence artificielle, 5181 protection des données, 2828 protection de la vie privée, 4488 traitement des données, 3027 criminalité informatique, 3033 piratage informatique, 6778 cryptographie, 6370 signature électronique, 4424 télécommunication, 6088 Internet.
- `parametres` : `eurovoc` (liste d'identifiants numériques, entiers ou textes), `celex_prefixes` (liste, défaut `["3"]`).
- Limites : pas de texte intégral, l'article contient le titre, la référence CELEX et la date ; le lien mène au texte sur EUR-Lex. Les identifiants EuroVoc sont vérifiés (chiffres seulement) avant d'être insérés dans la requête.

## JORF

- Source : archives incrémentales de l'open data DILA, `https://echanges.dila.gouv.fr/OPENDATA/JORF/JORF_<date>-<heure>.tar.gz` (index HTML listé, quelques centaines de Ko à ~6 Mo chacune). **2 archives par jour** (vers 0 h 30 et 21 h 30). Pas de flux RSS public pour le JORF.
- Le connecteur lit l'index et traite les archives non encore vues dans l'ordre chronologique (45 max par passage, les plus anciennes d'abord). Le curseur n'avance qu'à la date de la dernière archive réellement traitée ; une erreur réseau ou l'échéance arrête le passage sans perdre les archives déjà faites. Les noms des archives traitées sont gardés dans `memoire.archives` (10 derniers jours) : les archives du jour ne sont pas retéléchargées à chaque passage horaire. Une archive en 4xx ou corrompue est ignorée et comptée pour ne pas bloquer les suivantes.
- Lecture en mémoire (`connectors/archive.py`, rien sur disque) des seuls fichiers `texte/version/.../JORFTEXT*.xml` : flux décompressé borné (250 Mo), en-têtes tar (noms longs, pax) refusés au-delà de 64 Ko, fichiers de plus de 200 Ko sautés, chemins `..` ou absolus ignorés. Seuls les textes dont `DATE_PUBLI` est dans la fenêtre moins 3 jours sont gardés (les archives contiennent aussi de nouvelles versions consolidées de textes anciens). Les doublons de versions sont fusionnés par URL.
- Filtrage : mots-clés (insensible à la casse) dans le titre complet (`TITREFULL`). Le corps des textes est dans d'autres fichiers (`article/`), non lus : un texte qui ne mentionne le thème que dans ses articles n'est pas vu. Bruit attendu : concours « ingénieur des systèmes d'information », arrêtés créant des traitements de données personnelles.
- `parametres` : `natures` (liste de natures DILA, ex. `LOI`, `DECRET`, `ARRETE` ; vide = toutes), `mots_cles` (liste, remplace la liste par défaut : numérique ciblé, cybersécurité, systèmes d'information, données à caractère personnel, IA, communications électroniques, ANSSI, CNIL, Arcep...).
- Lien : `https://www.legifrance.gouv.fr/jorf/id/<JORFTEXT…>`.
- Premier passage : 45 archives, ~30 s (essai réel : 9 articles) ; le passage suivant rattrape le reste.

## Sécurité XML

`defusedxml` (dépendance ajoutée, verrouillée avec hashes) : `parse_xml_sur` appelle `fromstring(..., forbid_dtd=True)`. DTD et entités sont refusées par l'analyseur lui-même, quel que soit l'encodage (UTF-16 compris) ; l'élément concerné est ignoré.

## Options futures

- JORF : API Légifrance (PISTE) donnerait la recherche plein texte par thème et les dates exactes, mais exige un compte OAuth : écartée en P1.
- EUR-Lex : élargir aux propositions de la Commission (`celex_prefixes: ["3", "52"]`), ou utiliser les flux RSS personnalisés si un compte EUR-Lex est créé.
- JORF : lire les articles (`article/`) pour filtrer sur le corps des textes.
