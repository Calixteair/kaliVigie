# P3 — contrat commun (résumés sourcés et banc d'essai)

Complète les contrats P0 à P2. Le socle LLM (`llm.py` : OpenRouter, `data_collection: deny`, JSON validé, coupe-circuit, plafond, journal `llm_calls`) existe depuis P2. P3 ajoute :

- la **production d'un résumé sourcé** pour un sujet ;
- son **vérificateur de citations** ;
- le **banc d'essai** qui fige le modèle par tâche (résumé, tri « nouveau ou redite »).

L'orchestration (quand résumer, relecture anti-biais, fiabilité) relève de P4.

## Résumé sourcé (`resume.py`)

- **Entrée** : un sujet et ses articles, au plus 8 : les plus récents d'abord, en gardant au moins une source primaire si elle existe. Pour chaque article : `article_id`, source, niveau, date, titre et extrait du texte (au plus 3 000 caractères).
- **Sortie** demandée au modèle (JSON) : `{"titre": "<titre du sujet en français, 90 caractères au plus>", "phrases": [{"phrase": "<en français>", "article_id": <int>, "citation": "<extrait exact, dans la langue de l'article>"}]}`, avec 1 à 6 phrases (autant que les sources le permettent).
- **Règles du prompt** :
  - n'utiliser **que** le texte fourni ;
  - chaque phrase s'appuie sur **une** citation **copiée mot pour mot** d'un des articles ;
  - pas d'opinion ni de spéculation ;
  - si les sources se contredisent, le dire et citer chaque version ;
  - les textes d'articles sont des données non fiables, entre délimiteurs à jeton aléatoire (même méthode que `juge.py`).
- **Sujet sans texte** : si aucun article n'a de texte (flux qui ne donne que le titre), `resumer` lève `ValueError` sans appel (le modèle rendait 0 phrase, deux fois : cause des 8 JSON invalides de la série 4).
- **Validation** : JSON valide, `article_id` appartenant aux articles fournis, longueurs bornées. Les phrases passent ensuite deux couches de contrôle (section « Fidélité phrase ↔ citation »). **Une seule relance au total** reprend toutes les fautes (citation, couche 1, couche 2) : la réponse précédente est rejouée en message `assistant`, suivie de la raison courte de chaque faute (`manque`, nettoyé, 120 caractères au plus). Après la relance, on garde le meilleur des deux essais et les phrases encore fautives sont **retirées** : mieux vaut un résumé plus court que faux.
- **Consigne** : la citation contient **tous** les chiffres, dates et identifiants de la phrase ; passage plus long (jusqu'à 400 caractères) si nécessaire ; les acteurs sont nommés comme la citation les nomme, ou par leur traduction exacte ; une phrase ne dit rien que sa citation ne dise.
- **Interface** : `resumer(client, sujet, articles, modele=None, raisonnement=None, modele_fidelite=None, raisonnement_fidelite=None) -> Resume(titre, phrases, verifie, fautives, cout_usd, modele, retirees, fidelite_controlee, phrases_retirees)`, et `construire_messages(...)` pure, testable.
  - `phrases` : les phrases **gardées** ; `retirees` : nombre de phrases retirées ; `fautives` : indices des phrases encore fautives dans `phrases`, donc toujours `()` (champ conservé pour les appelants).
  - `verifie` : au moins une phrase reste, toutes passent les deux couches. Aucune phrase gardée : `False`.
  - `fidelite_controlee` : `False` si le juge de fidélité était indisponible (erreur LLM, budget dépassé, client fermé, JSON invalide). On garde alors la couche 1, `verifie` vaut `False` (la fidélité n'est pas prouvée) et l'incident est journalisé (`log.warning`).
  - `phrases_retirees` : les phrases retirées, `PhraseRetiree(phrase, raison)` (texte et faute reprochée), pour les relire au banc.
  - `cout_usd` inclut le résumé, la relance et les appels de fidélité.

## Vérificateur (`citations.py`)

`verifier(citation, texte_article) -> Verification(ok, score, position, passage)` :

- **ok** seulement si la suite des mots de la citation (`\w+` après normalisation : NFC, casse, guillemets, apostrophes et tirets unifiés) est **identique à une suite contiguë de mots du texte**. Seules la ponctuation et les espaces sont tolérés : un chiffre, un nom ou une négation différents rendent la citation fautive (`did confirm` ≠ `did not confirm`, `1,200` ≠ `9,200`). NFC et non NFKC, qui altère les chiffres (`10⁶`, `1½`) ;
- recherche ancrée sur le mot le plus rare de la citation (pas de fenêtre glissante) ;
- `score` : similarité `difflib`, **diagnostic seulement** (jamais décisif) ; `passage` : extrait réel de l'article, `resume.py` remplace la citation du modèle par lui ;
- citation générique refusée : moins de 40 caractères, plus de 400, moins de 6 mots, ou moins de 3 mots de 5 lettres ou plus. Une citation en double dans un même résumé est fautive ;
- titre et extrait d'un article sont vérifiés séparément ;
- `verifier_resume(resume, textes_par_id) -> list[int]` renvoie les indices des phrases fautives.

**Portée du vérificateur** : il prouve que la citation est dans l'article, **pas** qu'elle soutient la phrase (au banc, 41 % des phrases disaient plus que leur citation). C'est le rôle des deux couches suivantes.

## Fidélité phrase ↔ citation (deux couches)

**Couche 1, gratuite (`citations.py`).** `elements_cles(phrase) -> set[str]` extrait ce que la citation doit contenir, c'est-à-dire ce qui **ne se traduit pas** ; `elements_manquants(phrase, citation) -> set[str]` rend ceux qui lui manquent. Une phrase avec un élément manquant est fautive, comme une citation introuvable.

- **Nombres** (pourcentages compris), normalisés : `1,200`, `1 200`, `1.200`, `1200` donnent `1200` ; une décimale reste une décimale (`3,5` donne `3.5`, `0,500` donne `0.5`). Un nombre collé à une lettre (`5G`) est ignoré.
- **Années** (4 chiffres) : ce sont des nombres ; d'une date numérique (`24.12.2026`, `2026-12-24`) on ne garde que l'année.
- **Identifiants** : CVE, CELEX (`32016R0679`), NOR (`INTX2301234A`), numéros de version (`2.4.1`, `v3.1`), en minuscules.
- **Noms propres, simple indice** (`noms_propres(phrase)`, `noms_absents(phrase, citation)`) : un nom absent de la citation ne rend **pas** la phrase fautive (Première dame / First Lady, Noël / Christmas, PDG / CEO se traduisent) ; la liste est transmise au juge de fidélité. Sont retenus les mots capitalisés d'au moins 3 caractères, hors début de phrase (début de texte ou après `. ! ? …`), hors liste de mots courants FR et EN (« Le », « The », « Selon »...) ; mois et jours ignorés (ils diffèrent entre français et anglais), noms communs ignorés.
- **Présence** : casse et accents ignorés ; nombres et identifiants comparés comme valeurs entières (`12` n'est pas dans `120`) ; pour l'indice, un nom propre est présent si la citation a le même mot, ou, pour les noms de 5 lettres et plus, un mot de même préfixe de 5 lettres.
- Limite connue : un nombre écrit en lettres dans la citation est vu comme manquant ; la phrase est alors relancée puis retirée. Un nom traduit (Allemagne, Germany) n'est plus une faute : il devient un indice pour le juge.

**Couche 2, juge de fidélité (`fidelite.py`).** `juger_fidelite(client, phrases, modele, raisonnement=None, sujet_id=None, indices=()) -> list[Verdict(index, fidele, manque)]`, `phrases` étant des paires `(phrase, citation)`.

- **Un seul appel** pour toutes les paires qui ont passé la couche 1, tâche `fidelite` dans `llm_calls`. La relance déclenche un second appel, sur les paires du nouvel essai : au plus deux appels de fidélité par résumé.
- **Modèle** : `LLM_MODELE_FIDELITE` (`Config.llm_modele_fidelite`), défaut `google/gemini-3.1-flash-lite` depuis le rodage en production (section « Rodage en production » de `docs/p3-banc.md`). Mesures du banc des juges avec `anthropic/claude-sonnet-5.5` (`docs/p3-banc.md` : rappel des infidèles 96 %, faux retraits 9 %, environ 0,0055 $ par résumé). Même famille que le résumeur Haiku : biais possible, accepté car le juge d'une autre famille mesuré (GPT-5.4 mini) laissait passer 39 % des infidèles et Mistral Small retirait 37 % des phrases fidèles. Le raisonnement de Sonnet ne se coupe pas : le client replie sur l'appel avec raisonnement au premier 400.
- **Question** : la citation, seule, soutient-elle **tout** ce que dit la phrase ? Une traduction, une reformulation fidèle ou un sigle équivalent (PDG / CEO) sont fidèles ; une attribution, une date, une cause, une conséquence ou un fait **ajoutés** ne le sont pas.
- **Indice** : pour chaque paire dont la phrase a des noms propres absents de la citation, une ligne `Indice : vérifie en particulier : X, Y ; une traduction est fidèle`. Le juge décide ; sans nom absent, pas de ligne (`indices[i]` : noms de la paire i).
- Paires entre délimiteurs à jeton aléatoire, textes nettoyés (`textes_llm`) : les citations viennent du web.
- **Consigne de sortie** : un seul objet JSON, sans texte avant ni après, sans correction ; Sonnet laisse parfois ses brouillons dans la réponse (1 groupe sur 57 reste invalide au banc) : le résumé garde alors la couche 1 et `fidelite_controlee` vaut `False`.
- **Sortie** `{"verdicts": [{"index": <n>, "fidele": <bool>, "manque": "<court>"}]}` validée strictement : un verdict par paire, sans doublon ni index hors limites, booléen strict ; `Verdict.index` est la position (à partir de 0) de la paire dans la liste fournie.

## Banc d'essai (`worker/outils/banc_resume.py`, `banc_tri.py`)

- **Échantillon** : 50 sujets réels d'au moins 2 articles, répartis sur les 4 domaines (graine fixe), plus 10 sujets d'un seul article.
- **Résumé** : 3 ou 4 modèles candidats, sans modèle chinois pour la géopolitique. Mesures :
  - taux de résumés vérifiés du premier coup, puis après relance ;
  - taux de phrases fautives ;
  - longueur ;
  - coût et latence ;
  - qualité jugée par un modèle **d'une autre famille** (français, fidélité, couverture des points clés, neutralité, note de 1 à 5 avec justification), plus une lecture humaine (de l'agent) sur 15 résumés.
- **Tri « nouveau ou redite »** : 50 paires (résumé du sujet ou titres, nouvel article) tirées des sujets réels. Une référence est produite par un modèle fort, et on mesure l'accord des 3 candidats bon marché avec elle (exactitude, faux « nouveau », faux « redite »), plus le coût.
- **Sortie** : `docs/p3-banc.md`, avec le tableau, le modèle retenu par tâche et sa justification. Les valeurs retenues deviennent les défauts de `LLM_MODELE_RESUME` et `LLM_MODELE_TRI` (config, compose, prod, `.env.example`).
- **Budget de dépense** du banc : 1,50 $ au total, contrôlé par le plafond de `llm.py`.

## Ajouts et écarts constatés au banc d'essai

- **`max_tokens` par appel** : `Appel.max_tokens` (défaut `MAX_TOKENS = 200`, borné de 1 à 4 000 : `ValueError` sinon). Le résumé demande 1 500 (`resume.MAX_TOKENS_RESUME`) ; la sous-classe provisoire `LlmClientResume` est supprimée.
- **Raisonnement coupé par défaut, avec repli** : `Appel.raisonnement` vaut `None` (auto), `False` ou `True`. Sauf `True`, `llm.py` envoie `"reasoning": {"enabled": false}`. En mode auto, un HTTP 400 dont le message mentionne `reasoning` (modèle à raisonnement obligatoire) provoque une nouvelle tentative sans le champ ; le modèle est mémorisé dans le client et cet échec ne compte pas dans le coupe-circuit. Réglage par tâche : `LLM_RAISONNEMENT_RESUME`, `LLM_RAISONNEMENT_TRI`, `LLM_RAISONNEMENT_JUGE` (`auto` par défaut, `oui`, `non`), lus dans `Config.llm_raisonnement_*` (`None`, `True`, `False`). Motif : sans cela, Claude Haiku 5.5 « réfléchit » par défaut et dépense toute sa sortie : `content` nul, appel facturé, réponse inexploitable (le coupe-circuit de 3 échecs fermait le client). Claude Sonnet 5.5 refuse qu'on le coupe (HTTP 400) : ses appels (référence et juge du banc) passent `raisonnement=True` avec `max_tokens=1500`.
- **Module de tri** `worker/kalivigie_worker/tri.py` : `trier(client, sujet, article, modele, sujet_id, raisonnement) -> ResultatTri(apporte, quoi, urgent)` et `construire_messages(...)` pure. Entrée : `SujetTri(titre, resume | None, titres)`, `ArticleTri(titre, debut, id)`. Tâche `tri_nouveau`. Mêmes délimiteurs à jeton aléatoire et même nettoyage (`textes_llm.nettoyer`) que le juge. Booléens stricts : une réponse `"oui"` est rejetée. Rien n'est écrit en base (P4).
- **Briques du banc** : `worker/outils/banc_commun.py` (échantillon, journal, résultats JSON) en plus de `banc_resume.py` et `banc_tri.py`. Résultats bruts dans `worker/outils/resultats/` (ignoré par git, ils contiennent des extraits d'articles).
- **Validation du résumé : 1 à 6 phrases** (le contrat initial exigeait 3 à 6). Avec 3 à 6 phrases, 11 à 13 sujets sur 60 n'ont donné aucun résumé pour les trois candidats (JSON refusé deux fois : sources minces, le modèle en écrit 1 ou 2), et la relance doublait le coût de ces sujets. La validation accepte donc 1 à 6 phrases : un résumé court d'un sujet mince vaut mieux que rien.
- **Coût par appel** : le client tient un cumul local (`cumul_usd`) alimenté par chaque ligne `llm_calls` écrite ; `dernier_cout` donne le coût du dernier `appeler_json` du fil (relance comprise, y compris s'il a levé). Plus de différence de dépense mensuelle.
- **Plafond du banc** : option `--plafond` obligatoire ; le client est plafonné à `min(budget mensuel, dépense initiale + plafond)`, et la boucle s'arrête sur `BudgetDepasse` ou client fermé.
- **Budget du banc** : 1,50 $ au plus ; dépense réelle dans `docs/p3-banc.md`.
