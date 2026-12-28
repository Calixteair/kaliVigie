# P4 — contrat commun (intelligence)

Complète les contrats P0 à P3. P4 enchaîne, dans le worker, ce que P2 et P3 savent faire séparément : suivre l'évolution des sujets, noter leur fiabilité et leur importance, résumer seulement quand c'est utile, relire les résumés sensibles.

## Migration

`db/migrations/0004_intelligence.sql` (déjà écrite) :
- `sources.groupe` ;
- index du tri en attente ;
- colonnes de `sujets` : `nb_sources_independantes`, `contradiction`, `fidelite_controlee`, `phrases_retirees`, `relu_le`, `evalue_le` ;
- suivi du résumé : `resume_tente_le` (éligibilité, posée à chaque tentative), `resume_echecs` ; `resume_le` n'est posée que si un résumé est écrit ;
- suivi de la relecture : type `statut_relecture` (`non_tire`, `ok`, `probleme`, `echec`), `relecture_statut`, `relecture_echecs`, `relecture_detail` ;
- `sujet_articles.tri_echecs`.

## Passage `intelligence` (toutes les 10 min, verrou consultatif, budget de temps)

1. **Évolution** (`evolution.py`) : pour chaque ligne `sujet_articles` où `apporte is null`, par ordre de date.
   - **Premier article d'un sujet** : `apporte = true`, `apport = 'nouveau sujet'`, sans LLM. `urgent` vient des règles du pack (ci-dessous).
   - **Article suivant** : tri LLM (`tri.trier`, modèle `LLM_MODELE_TRI`), en comparant au résumé du sujet s'il existe, sinon aux titres des 5 articles précédents.
     - On enregistre `apporte`, `apport` et `urgent` (`urgent` n'est vrai que si `apporte` l'est).
     - Si `apporte` est vrai : ligne dans `evenements_sujet` (`type = 'nouveau'`, description = `apport`) et `sujets.dernier_nouveau_le = date de l'article`.
   - **Urgence par règles**, sans LLM : un article d'une source connecteur `cisa_kev` n'est **plus** urgent d'office (voir « Criticité opérationnelle ») ; il reste `apporte` (`apport = 'ajout au catalogue KEV'`). Une entité forte présente dans `urgent_si` ne sert pas en V0 : le texte libre du pack est ignoré, on le note seulement.
   - **Sans LLM** (clé absente, budget dépassé, client fermé) : `apporte` reste NULL et on réessaie au passage suivant. On ne bloque jamais le reste.
2. **Fiabilité et importance** (`fiabilite.py`, règles pures, sans LLM), pour les sujets touchés depuis `evalue_le`.
   - **Sources indépendantes** : nombre de valeurs distinctes de `coalesce(sources.groupe, hôte de sources.url)` parmi les articles du sujet.
   - **Fiabilité** :
     - `rouge` si le dernier résumé signale une **contradiction**, ou s'il n'y a qu'une source et qu'elle n'est ni `officiel` ni `reference` ;
     - `verte` s'il y a une source primaire `officiel` ou `reference` (décision du 2026-12-12 ; raison « source primaire de référence (nom) »), ou au moins 3 sources indépendantes dont au moins une `officiel` ou `reference` ;
     - `orange` sinon.
     - **Géopolitique** : si toutes les sources viennent du même pays (toute origine rattachée à un pays : officielle, d'État, média public ou privé ; décision du 2026-12-11), la fiabilité est plafonnée à `orange`, avec la raison « une seule partie s'exprime (sources XX) ». Une confirmation par un autre camp exige une source `officiel` ou `reference` de ce camp.
   - `fiabilite_raisons` : liste de phrases courtes en français, par exemple « 3 sources indépendantes », « source primaire officielle (CERT-FR) », « source primaire de référence (Have I Been Pwned) », « affirmé par une seule partie », « sources contradictoires ».
   - **Importance** (de 0 à 1, coefficients dans la config) :
     - base selon le nombre de sources indépendantes : 1 → 0,1 ; 2 → 0,3 ; 3 ou 4 → 0,5 ; 5 et plus → 0,7 ;
     - +0,2 si une source primaire est présente ;
     - +0,2 si un article est urgent ;
     - plafond à 1.
   - **Niveaux** : `important` si l'importance est au moins `SEUIL_IMPORTANT` (0,4), `majeur` si elle est au moins `SEUIL_MAJEUR` (0,7). Ces défauts accompagnent le barème d'importance du lot évolution ; ils sont repris dans la config, les deux `compose.yaml` et `.env.example`.
   - Le passage met à jour `evalue_le`.
3. **Synthèse** (`synthese.py`) : on résume un sujet `actif` si **toutes** ces conditions sont réunies.
   - Il atteint le niveau demandé pour au moins un de ses domaines :
     - niveaux par utilisateur dans `user_packs` ; un pack sans ligne pour un utilisateur prend `NIVEAU_PAR_DEFAUT` (`important`) ; un pack désactivé ne compte pas ; sans utilisateur, `NIVEAU_PAR_DEFAUT` pour tous les packs ; si aucun seuil n'est défini, on le journalise ;
     - `tout` : n'importe quel sujet ; `important` : importance d'au moins `SEUIL_IMPORTANT` ; `majeur` : importance d'au moins `SEUIL_MAJEUR`.
   - Il compte au moins `RESUME_MIN_ARTICLES` articles (défaut 2), sauf s'il est urgent : un sujet urgent est toujours résumé (même définition que la diffusion).
   - Il a du nouveau : il existe un événement `nouveau` avec `cree_le > coalesce(resume_tente_le, '-infinity')`. On ne compare **pas** `dernier_nouveau_le`, qui est une date d'article (parfois future ou antérieure au résumé). Un sujet dont la dernière tentative a échoué (`resume_echecs` entre 1 et 2) est aussi éligible.

   Ensuite :
   - **Garde-fou budgétaire** : quand la dépense du mois dépasse 80 % du budget, seuls les sujets `majeur` sont résumés.
   - Appel de `resume.resumer`, avec les modèles et réglages de raisonnement de la config.
   - **Tentative** : `resume_tente_le` est posée (à l'heure relevée avant l'appel, pour qu'un événement créé pendant l'appel reste neuf) à chaque tentative, réussie ou non.
   - **Résumé écrit** : `sujets.resume` (phrases avec `article_id` et le **passage réel**), `titre` (si non vide), `resume_verifie`, `fidelite_controlee`, `phrases_retirees`, `contradiction`, `resume_le`, une ligne `evenements_sujet` (`type = 'resume'`) ; `resume_echecs` et `relecture_echecs` repassent à 0.
   - **Résumé vide** (toutes les phrases retirées) : le résumé précédent, `resume_le` et l'avertissement ne bougent pas ; seule `resume_tente_le` est posée, `resume_echecs` repasse à 0. On journalise. La relecture ne repart donc pas.
   - **Échec** (`JsonInvalide`, `LlmError` hors indisponibilité globale, `ValueError`, exception inattendue journalisée par `log.exception`) : `resume_echecs` +1, `resume_tente_le` posée, sujet exclu du reste du passage. Il est retenté aux passages suivants jusqu'à 3 échecs ; au-delà, il attend un **nouvel** événement `nouveau`. Le compteur repasse à 0 au prochain résumé réussi. `BudgetDepasse` et un client LLM fermé arrêtent le lot sans compter d'échec.
   - **Contradiction** : `resume.py` demande au modèle un champ booléen `contradiction`, validé en booléen strict et ajouté à `Resume` (rejoué aussi dans la relance).
4. **Relecture anti-biais** (`relecture.py`) : sujets des domaines dont le pack a `exige_origine` à 100 %, autres domaines à 5 %. Le tirage est déterministe : hachage de `sujet_id` et de `resume_le`. Seuls les résumés écrits (`resume_le`) sont relus.
   - Modèle **d'une autre famille** que le résumeur (`LLM_MODELE_RELECTURE`, défaut `google/gemini-3.1-flash-lite`) ; `ConfigError` si le préfixe avant `/` est le même que `LLM_MODELE_RESUME`.
   - Le relecteur voit les mêmes articles que le résumeur (`charger_sujet` + `choisir_articles`) plus les articles cités par le résumé, avec source et origine.
   - Question posée : « le résumé est-il équilibré au regard des sources ? Un point de vue, une partie ou une nuance présents dans les sources ont-ils disparu ? Une partie est-elle présentée comme un fait alors qu'elle est seulement affirmée ? »
   - Sortie JSON : `{"probleme": bool, "type": "omission_point_de_vue" | "affirmation_presentee_comme_fait" | "partie_absente" | "autre" | null, "detail": "<une phrase courte>"}`. `type` est obligatoire si `probleme` est vrai.
   - L'**avertissement affiché** est un gabarit du code, choisi par `type` (ex. « Résumé possiblement déséquilibré : un point de vue des sources est absent »). `detail` est nettoyé, sans URL, borné à 200 caractères, et stocké à part dans `relecture_detail` ; il n'est pas affiché tel quel.
   - **Statuts** (`relecture_statut`, avec `relu_le`) :
     - `non_tire` : non tiré, aucun appel, avertissement et détail inchangés ;
     - `ok` : avertissement et détail remis à NULL ;
     - `probleme` : avertissement (gabarit) et détail écrits ;
     - `echec` : 3 réponses invalides (`relecture_echecs`) ; avertissement inchangé. À afficher comme « non relu », jamais comme « relu sans problème ». Avant le 3e échec, le sujet est retenté aux passages suivants (exclu du reste du passage en cours).
   - Mêmes délimiteurs et même nettoyage que les autres prompts.

Une erreur sur un sujet (toute exception) est journalisée avec `log.exception` sans bloquer les autres ; le verrou de réinitialisation (`sujets.reinitialiser`) prend aussi `LOCK_INTELLIGENCE`.

Chaque étape s'exécute par lot, avec des transactions courtes. L'appel LLM se fait **hors** transaction.

## Interfaces Python

| Module | Propriétaire | Interface |
|---|---|---|
| `evolution.py` | lot évolution | `suivre(conn, client, config, limite) -> RapportEvolution(tries, nouveaux, redites, urgents, replis, erreurs)` |
| `fiabilite.py` | lot évolution | `evaluer(conn, packs, config, limite) -> RapportEvaluation(evalues)` ; fonctions pures `fiabilite(sources, contradiction, pack_ids) -> (couleur, raisons)` et `importance(...) -> float` testables sans base |
| `sync.py` | lot évolution | renseigne `sources.groupe` |
| `synthese.py` | lot synthèse | `synthetiser(conn, client, config, packs, limite) -> RapportSynthese(resumes, vides, sautes_budget, erreurs)` |
| `relecture.py` | lot synthèse | `relire(conn, client, config, packs, limite) -> RapportRelecture(relus, problemes, ecartes, erreurs)` |
| `resume.py` | lot synthèse | champ `contradiction` ajouté à la sortie et à `Resume` |
| `intelligence.py` | lot synthèse | `passer(conn, config, packs, arret) -> RapportIntelligence` : enchaîne évolution, évaluation, synthèse, puis réévaluation des sujets résumés (la contradiction change la fiabilité), puis relecture ; verrou consultatif et budget de temps |
| `config.py`, `__main__.py` | lot synthèse | `SEUIL_IMPORTANT`, `SEUIL_MAJEUR`, `NIVEAU_PAR_DEFAUT`, `LLM_MODELE_RELECTURE`, `INTELLIGENCE_BUDGET_SECONDES` ; sous-commande `intelligence` ; tâche toutes les 10 min dans `run` |

## Règles
- Tests sans réseau, avec de faux clients LLM. Pour la base, mêmes conventions et même fixture que `conftest.py`.
- Fonctions de moins de 30 lignes, `ruff` propre.
- Aucun texte d'article dans les logs.

## Écarts constatés à l'implémentation (lot synthèse)
- `synthetiser` et `relire` prennent un paramètre facultatif `arret` (testé entre deux sujets). `passer` prend `journal` (connexion autocommit pour `llm_calls`, ouverte si absente) et `limite` (éléments au plus par étape, `intelligence --limite N`).
- `RapportRelecture` gagne `ecartes` (sujets non tirés, statut `non_tire`, avertissement inchangé). Voir les statuts et les échecs de relecture ci-dessus.
- Sujet sans texte : `ValueError` de `resumer`, compté comme échec de résumé (`erreurs`) ; résumé vide : `vides`, seule `resume_tente_le` est posée.
- `passer(...)` et `synthetiser`/`relire` partagent un ensemble `exclus` de sujets déjà vus dans le passage ; `_par_lots` ne compte comme progrès que les éléments sortis de la file (`RapportEvolution.sortis`, `resumes + vides`, `relus + ecartes`).
- `--limite N` (intelligence) : au plus N éléments menés à terme par étape (articles sortis de la file, sujets évalués, résumés écrits ou vides, relectures faites ou écartées) ; les échecs ne comptent pas.
- Dates de référence : `dates.py` (`DATE_REF_SQL`), utilisée par `sujets.py` et `resume.py`.
- `sujets.verrou(conn, cle)` et `sujets.cumuler` sont communs à l'analyse et à l'intelligence.
- `resume.py` : `contradiction` est obligatoire dans la réponse du modèle (booléen strict) ; un champ absent déclenche la relance JSON.
- `LLM_MODELE_RELECTURE` par défaut : `google/gemini-3.1-flash-lite` (0,25 / 1,50 USD par million de jetons d'entrée / sortie, OpenRouter ; auparavant `openai/gpt-5.4-mini`, voir docs/p3-banc.md).
- Le garde-fou budgétaire est relu à chaque sujet non majeur (la dépense croît pendant le lot).

## Criticité opérationnelle

Remplace « tout ajout KEV est urgent » (59 urgents sur 107 sujets) par une règle gravité × exposition. Migration `0005_criticite.sql`.

**Tables et colonnes**
- `cve_infos(cve, cvss, vecteur, kev, rancongiciel, nvd_le, nvd_echecs, nvd_tente_le, maj_le)` : `kev` et `rancongiciel` (`knownRansomwareCampaignUse = Known`) sont écrits par le runner des connecteurs (`Resultat.kev`) ; `cvss`, `vecteur`, `nvd_le`, `nvd_echecs` et `nvd_tente_le` par l'enrichissement NVD. `maj_le` n'avance que si une valeur utile change.
- `inventaire(id, user_id, produit, alias[], ajoute_le)`, unique sur `(coalesce(user_id, 0), lower(produit))`. En V0, `user_id` NULL est l'inventaire global ; l'évaluation lit tous les produits. Un trigger pose `worker_state['inventaire_maj_le']` (colonne `maj_le`) quand une ligne est ajoutée, retirée ou modifiée pour de bon (un ajout identique ou le retrait d'un produit absent ne pose rien) ; la P6 peut donc écrire directement dans la table.
- `sujets.criticite` (`critique`, `elevee`, `moyenne`, `faible`, NULL), `sujets.concerne`, `sujets.urgent_criticite`, `sujets.criticite_raisons` (jsonb, `[]` par défaut ; les raisons de gravité et d'exposition n'entrent pas dans `fiabilite_raisons`).

**Gravité, calculée par CVE** (`sujet_entites` de type `cve`) : chaque CVE prend son niveau à partir de **son** CVSS et de **sa** présence dans KEV (« exploitée »). On ne mélange jamais le score d'une CVE et l'exploitation d'une autre.
- `critique` : CVSS ≥ 9 et exploitée ; `elevee` : CVSS ≥ 7, ou exploitée avec CVSS inconnu ; `moyenne` : CVSS ≥ 4 ; `faible` : le reste ; sans CVSS ni KEV : pas de niveau.
- Niveau du sujet : le maximal de ses CVE. Une CVE à 9,8 non exploitée et une CVE à 5,0 exploitée donnent `elevee`, pas `critique`.
- La CVE retenue pour la raison affichée est celle du niveau maximal (à niveau égal : exploitée d'abord, puis CVSS le plus haut) : « Critique : CVE-2026-1, CVSS 9,8, exploitée activement, utilisée par des rançongiciels ». L'usage par un rançongiciel n'entre pas dans le niveau.

**Exposition** : `concerne` si un produit de l'inventaire (nom ou alias) apparaît dans les termes d'entités des articles ou dans leurs titres, en mots entiers, sans casse, sans accents et sans différence de blancs (espaces insécables comprises : `entites.normaliser`, `entites.motif_mot`). Elle ne se calcule **que pour les sujets qui portent une CVE et pour ceux du domaine `fuites`** ; `criticite.produits_concernes` reste réutilisable (le domaine `fuites` l'étend, voir « Fuites de données » ci-dessous).
- Nom ou alias de moins de 3 caractères refusé par `inventaire ajouter` (message : ajouter un alias explicite, par exemple « golang »), comme un produit vide ou de plus de 100 caractères (code de sortie 2).
- **Noms courants** (`criticite.MOTS_COURANTS` : Edge, Teams, Exchange, Office, Go, Notes, Chrome…) : un nom d'un seul mot de cette liste ne compte que dans le titre brut, avec la casse de l'inventaire, et si le même titre contient aussi le reste d'un nom composé du produit (l'éditeur : « Microsoft » pour l'alias « Microsoft Exchange »). Les termes d'entités ne servent pas (ils viennent d'un repérage sans casse). Un alias long, non courant, suffit seul. « Attackers go after… », « edge devices », « Red teams », « Crypto exchange hacked » ne concernent donc personne.

**Urgence** (`criticite.urgent`), calculée **pour chaque CVE** puis réunie par « ou », **toujours à condition que le sujet soit concerné** : une CVE `critique` ou `elevee` ; ou CVSS ≥ 4 et exploitée. Depuis le 2026-12-28, une CVE critique qui ne touche pas l'inventaire n'est plus urgente : en production, ces ajouts KEV (souvent d'anciennes CVE) faisaient 27 alertes sur 34 en une journée. Elle reste visible dans le digest et l'app. Les autres ajouts KEV restent importants par le bonus « source primaire » et la corroboration. Hors CVE, l'urgence du LLM (corroborée) est conservée telle quelle.

**Où l'urgence est portée** : `sujets.urgent_criticite`, recalculée (donc idempotente) à chaque évaluation. Une ligne `sujet_articles.urgent` ne convient pas : une CVE élevée sur un produit de l'inventaire, vue seulement par des flux RSS, n'a aucun article KEV à marquer, et l'urgence change quand le CVSS ou l'inventaire changent, ce qu'un drapeau d'article figé par le tri ne suit pas. **Une seule source d'urgence pour les sujets à criticité** : si `sujets.criticite` n'est pas NULL, l'importance ignore `sujet_articles.urgent` (LLM) et ne prend que `urgent_criticite` ; sans criticité (pas de CVE, ou CVE sans CVSS ni KEV), l'urgence du LLM compte comme avant.

**Évaluation** : `fiabilite.evaluer` appelle `criticite.evaluer_sujet` et écrit `criticite`, `criticite_raisons`, `concerne`, `urgent_criticite`. Un sujet est réévalué quand une de ses CVE change (`cve_infos.maj_le > evalue_le`) et, s'il porte une CVE, quand `evalue_le` est antérieur au marqueur `inventaire_maj_le`. Plus aucune mise à jour de masse. La migration `0005` efface l'ancien `sujet_articles.urgent` des articles `cisa_kev` et remet `evalue_le` à NULL sur leurs sujets.

**Fuites de données** (domaine `fuites`, `packs/fuites.yaml`) : un sujet du domaine sans CVE reçoit `concerne` (même calcul d'exposition que ci-dessus), une confirmation et une urgence. `criticite` reste NULL (pas de CVSS) ; l'urgence est écrite dans `urgent_criticite` et la raison dans `criticite_raisons`.
- **Confirmée** si au moins une source du groupe Have I Been Pwned (`criticite.GROUPE_HIBP`), ou au moins 2 sources indépendantes, ou une fiabilité qui n'est pas `rouge` (`criticite.motif_confirmation`). Sinon, simple revendication.
- **Urgente** si elle concerne un produit de l'inventaire **et** qu'elle est confirmée (`criticite.urgent_fuite`). Une revendication seule reste visible et marquée « te concerne », sans être urgente ; une fuite confirmée qui ne concerne personne n'est pas urgente non plus.
- Raisons : « Te concerne : Free Mobile (ton inventaire) », « Fuite confirmée (Have I Been Pwned | 2 sources indépendantes | fiabilité orange) » ou « Revendication non confirmée ».
- Comme pour une CVE, l'urgence du LLM est ignorée : le bonus d'urgence de l'importance ne suit que `urgent_criticite`. Un changement d'inventaire réévalue aussi les sujets du domaine `fuites`.

**Enrichissement NVD** (`cve.py`, étape `nvd` du passage `intelligence`, avant l'évolution ; sous-commande `cve`)
- API publique 2.0 : `GET https://services.nvd.nist.gov/rest/json/cves/2.0?cveId=CVE-…`, en-tête `apiKey` si `NVD_API_KEY`. Réponse : `vulnerabilities[].cve.metrics.cvssMetricV40 | V31 | V30 | V2 []`, chaque entrée `{source, type: Primary|Secondary, cvssData: {version, vectorString, baseScore}}` (vérifié le 2026-12-12 sur CVE-2021-44228).
- Score retenu : v4.0, sinon v3.1, sinon v3.0 (jamais v2) ; dans une version, l'entrée `Primary` (NVD) avant `Secondary`. Un vecteur qui contient un caractère non imprimable est refusé (le score est gardé).
- Écriture : `cvss = coalesce(nouveau, ancien)`, idem `vecteur` : une réponse vide n'écrase jamais un score connu ; `maj_le` n'avance que si le score change.
- Débit : délai de 6,5 s entre requêtes sans clé (5 par 30 s), 0,7 s avec clé (50 par 30 s). Lectures bornées et échéance de `connectors/base.py` (`NVD_BUDGET_SECONDES`, 180 s), User-Agent `kaliVigie/0.1`. Un verrou consultatif (`LOCK_NVD`) empêche un `cve` manuel de doubler le débit du worker : le second repart sans rien lire.
- Sélection (SQL, avant le `limit`) : CVE des sujets actifs au motif `CVE-[0-9]{4}-[0-9]{4,7}` ASCII (`entites.CVE`, `entites.CVE_SQL`), 25 au plus par passage, dont la lecture est due : jamais lue ; ou lue il y a plus de 12 h tant que `cvss` est NULL (failles du jour pas encore notées) ; ou lue il y a plus de 7 jours. Ordre : `kev` d'abord, puis le sujet le plus récemment actif (`sujets.maj_le`).
- Échec par CVE (réseau, HTTP, JSON illisible ou trop profond, `RecursionError`, écriture) : journalisé sans contenu, compté dans `RapportCve.echecs`, mémorisé dans `nvd_echecs` et `nvd_tente_le` ; nouvel essai après 1 h, 6 h, 24 h, puis 7 jours. Une CVE fautive ne tue pas le passage. Un 403 ou 429 arrête le passage sans être imputé à la CVE.

**KEV** (`connectors/cisa_kev.py`, `connectors/runner.py`) : un article par ajout de la fenêtre de collecte, mais une `InfoKev` pour **toute** entrée valide du catalogue. L'upsert dans `cve_infos` ne s'écrit (et `maj_le` n'avance) que si `kev` ou `rancongiciel` change.

**CLI** : `python -m kalivigie_worker inventaire lister | ajouter <produit> [--alias a,b] | retirer <produit>` ; `python -m kalivigie_worker cve`. Réajouter un produit sans `--alias` garde ses alias ; `--alias ""` les vide. L'interface web (P6) reprendra la table `inventaire`.

**Config** : `NVD_API_KEY` (optionnelle, compose, `.env.example`, secret `app` d'OpenBao via `setup-bao.sh set NVD_API_KEY`), `NVD_BUDGET_SECONDES` (compose, `deploy/prod/compose.yaml`, `.env.example`).

**Limites** : les termes d'entités ne viennent que des listes des packs : un produit absent de ces listes n'est vu que dans les titres.
