# P3 — banc d'essai : résumé sourcé et tri « nouveau ou redite »

Mesures du 2026-12-11 sur la base de dev (1 420 articles, 1 246 sujets dont 57 d'au moins 2 articles). Prix OpenRouter lus sur `/api/v1/models` le même jour (USD par million de jetons, entrée/sortie).

## Méthode

- **Échantillon** (graine 20261211, `banc_commun.echantillon`) : **50 sujets d'au moins 2 articles** répartis sur les 4 domaines (cyber 11, géopolitique 11, IA 14, réglementation 14 : il n'y en a que 11 en cyber et en géopolitique, le reste est partagé), plus **10 sujets d'un seul article**. Il y avait 57 sujets d'au moins 2 articles : 7 ne sont pas dans l'échantillon.
- **Candidats** (3, pas 4 : voir le budget) : `mistralai/mistral-small-2603` (0,15/0,60, défaut précédent), `google/gemini-3.1-flash-lite` (0,25/1,50), `anthropic/claude-haiku-5.5` (0,10/0,50). Aucun modèle chinois. Les Gemini « flash » complets (0,75 à 1,50 en entrée) et GPT-5.4 mini (0,75/4,50) étaient trop chers pour le budget et la tâche.
- **Résumé** : `resumer()` du module de production (8 articles au plus, 3 000 caractères chacun, une relance). Mesures : vérifié au 1er essai (un seul appel réussi), vérifié après relance, phrases fautives, longueur en mots, coût et latence (somme du journal `llm_calls`, relances comprises), échecs (aucun résumé).
- **Juge qualité** : famille différente du candidat. **Claude Sonnet 5.5** juge Mistral et Gemini ; **GPT-5.4 mini** juge Haiku. Critères : français, fidélité (chaque phrase est-elle appuyée par sa citation), couverture, neutralité, note globale de 1 à 5 avec justification, sortie JSON. Les 30 premiers sujets de l'échantillon (entrelacés par domaine) sont jugés ; les échecs réduisent d'autant.
- **Contrôle croisé** : 12 sujets sont re-jugés par l'autre juge, pour voir si l'écart de juge fausse la comparaison.
- **Lecture humaine** : 15 résumés lus (5 par candidat), voir plus bas.
- **Tri** : 50 paires (sujet, article le plus récent) tirées des 50 sujets de l'échantillon ; le sujet est décrit par son titre et par le titre et les 200 premiers caractères de chaque autre article. Référence : Claude Sonnet 5.5. Accord des 3 candidats avec elle.

## Résumé

Sur les 60 sujets (n = résumés obtenus) :

| Modèle | Résumés obtenus | Vérifiés 1er essai | Vérifiés après relance | Phrases fautives | Mots | Coût / résumé | Latence |
|---|---|---|---|---|---|---|---|
| Mistral Small | 49 / 60 | 69 % | 86 % | 2,9 % | 107 | 0,00075 $ | 5,0 s |
| Gemini 3.1 flash-lite | 47 / 60 | 94 % | 98 % | 0,5 % | 74 | 0,00107 $ | 2,3 s |
| **Claude Haiku 5.5** | 47 / 60 | **100 %** | **100 %** | **0 %** | 95 | **0,00055 $** | 2,6 s |

Qualité jugée (échelle 1 à 5), sur les 23 sujets jugés pour les trois candidats :

| Modèle (juge) | Français | Fidélité | Couverture | Neutralité | Note |
|---|---|---|---|---|---|
| Mistral Small (Sonnet 5.5) | 4,35 | 2,91 | 3,39 | 4,04 | 3,26 |
| Gemini 3.1 flash-lite (Sonnet 5.5) | 4,70 | 3,22 | 3,30 | 4,52 | 3,43 |
| Claude Haiku 5.5 (GPT-5.4 mini) | 3,65 | 2,61 | 3,61 | 4,83 | 3,04 |

Contrôle croisé (11 sujets communs, note globale) : Mistral 3,00 par Sonnet puis 3,00 par GPT ; Gemini 3,36 puis 3,18 ; Haiku **3,18 par Sonnet** contre 2,55 par GPT. GPT-5.4 mini est un juge plus sévère que Sonnet d'environ 0,6 point sur Haiku : la note de Haiku au tableau est sous-estimée, et à juge égal les trois candidats sont à 3,0 à 3,4, écarts que 11 à 23 sujets ne distinguent pas.

Le résumé échoue pour 11 à 13 sujets sur 60 chez les trois : écart de contrat sur le nombre de phrases (voir `docs/p3-contrat.md`). Ce n'est pas un critère de choix, mais il double le coût de ces sujets.

### Lecture humaine (15 résumés)

- **Mistral Small** : le plus long, en général fidèle mais il ajoute parfois ce que sa citation ne dit pas (un chiffre ou un contexte repris d'une autre phrase) et se répète (deux phrases sur la même peine).
- **Gemini flash-lite** : le plus court et le plus fluide, le meilleur français. Remplit parfois avec des phrases vides (« confirmé par une déclaration similaire en anglais », citant le titre traduit) ou conclut un peu au-delà de sa citation.
- **Haiku 5.5** : phrases concrètes (chiffres, versions, échéances), chacune appuyée par une citation qui dit bien ce qu'elle porte ; ton le plus neutre. Défauts : redites quand les sources sont des traductions du même article, et quelques tournures un peu lourdes.

## Tri « nouveau ou redite »

Référence Sonnet 5.5 : 21 paires « nouveau » sur 50 (6 « urgent »). Coût de la référence : 0,0028 $ par paire.

| Modèle | Exactitude | Faux « nouveau » | Faux « redite » | Accord « urgent » | Coût / paire | Latence |
|---|---|---|---|---|---|---|
| Mistral Small | 84 % | 3 | 5 | 86 % | 0,00011 $ | 0,65 s |
| Gemini 3.1 flash-lite | 84 % | 5 | 3 | 92 % | 0,00023 $ | 1,0 s |
| **Claude Haiku 5.5** | **86 %** | 6 | **1** | 90 % | 0,00014 $ | 0,76 s |

Un faux « redite » fait manquer une information, un faux « nouveau » ne coûte qu'une relecture : Haiku n'en oublie qu'un seul. Les différences d'exactitude (1 paire sur 50) ne sont pas significatives ; le profil d'erreur et le coût décident.

## Modèle retenu

- **Résumé : `anthropic/claude-haiku-5.5`.** Seul à vérifier 100 % de ses résumés au premier essai (donc une seule requête par résumé), aucune phrase fautive, le moins cher, la meilleure couverture et la meilleure neutralité ; le français et la fidélité jugée sont comparables aux autres une fois le juge corrigé. Le projet dépend de la fiabilité des citations avant l'élégance du style, qui est le point faible de Haiku.
- **Tri : `anthropic/claude-haiku-5.5`.** Exactitude égale ou supérieure, un seul faux « redite », coût de 0,00014 $ par paire. Un seul modèle pour les deux tâches. Mistral Small reste le juge de regroupement (inchangé).
- Défauts mis à jour : `config.py`, `compose.yaml`, `deploy/prod/compose.yaml`, `.env.example`.

## Coût estimé

Coût mesuré : 0,00055 $ par résumé obtenu, 0,0009 $ en comptant les appels d'échec ; 0,00014 $ par tri. Volume du corpus de dev (un mois de collecte, tous domaines) : 1 246 sujets, 57 d'au moins 2 articles.

- Résumer seulement les sujets d'au moins 2 articles, avec 3 mises à jour chacun : environ 230 résumés, soit **0,2 $ par mois**.
- Résumer tous les sujets une fois plus 230 mises à jour : environ 1 500 résumés, soit **1,4 $ par mois**.
- Trier chacun des 1 420 articles : 0,2 $ par mois.

Soit 0,4 à 1,6 $ par mois, loin du plafond de 10 $.

## Limites

- Échantillon réduit : 3 candidats, 23 sujets jugés en commun, 50 paires de tri. Les écarts de qualité de moins de 0,4 point ne sont pas significatifs.
- Deux juges différents : GPT-5.4 mini est plus sévère que Sonnet ; seul le contrôle croisé sur 11 sujets permet de comparer. La référence du tri est un modèle (Claude Sonnet 5.5), pas un humain : l'« exactitude » mesure l'accord avec lui, pas la justesse.
- **Première série faite avec une validation de 3 à 6 phrases** (d'où les 11 à 13 échecs par candidat, désormais 1 à 6) **et un vérificateur de citations à 0,90** (tolérant), que le lot de correction rend strict (mots identiques) : les taux de vérification du tableau ne valent plus pour le code actuel, d'où la série « Après corrections ».
- La lecture humaine porte sur 15 résumés, lus par l'agent qui a conduit le banc.
- Le tri est mesuré avec des titres et des débuts d'articles comme « résumé du sujet » : aucun résumé produit n'existait encore en base.
- Les résumés ont une langue source mélangée (anglais, français, coréen, espagnol) ; le vérificateur de citations compare dans la langue de l'article.
- Les prix et les modèles OpenRouter changent : refaire le banc si le défaut change.
- Premier passage raté : Haiku 5.5 raisonne par défaut et vidait sa sortie ; le banc a été refait après avoir coupé le raisonnement (voir le contrat). Cet incident a aussi consommé une partie du budget.

## Dépense du banc

Environ **0,85 $** (journal `llm_calls`, hors juge de regroupement), sous les 1,50 $ : résumés des trois candidats 0,23 $ (dont 0,09 $ perdus avec Haiku avant la correction du raisonnement), juges de qualité 0,33 $ (contrôle croisé compris), tri 0,20 $ (référence Sonnet 0,15 $). Le mois en cours totalise 0,92 $ avec les 0,07 $ de développement, pour un plafond fixé à 1,60 $ (`LLM_BUDGET_MENSUEL_USD=1.60`).

## Après corrections (2026-12-11, seconde série)

Code corrigé : vérificateur de citations **strict** (mots identiques, citation de 40 caractères au moins), résumé de **1 à 6 phrases**, relance qui rejoue la réponse précédente avec la liste des phrases fautives. Seul Haiku 5.5 est remesuré (`banc_resume.py --modele anthropic/claude-haiku-5.5 --plafond 0.30`), sur la même méthode et le même échantillon (graine 20261211) : **60 sujets** (50 d'au moins 2 articles, 10 d'un seul). La base a été reconstituée pour l'occasion (2 574 articles collectés, 2 197 sujets dont 57 d'au moins 2 articles, 287 articles pas encore analysés) ; les sujets ne sont donc pas ceux de la première série, la comparaison est indicative. Pas de juge de qualité cette fois (dépense) : seules la vérification des citations et une lecture humaine sont mesurées. Mistral et Gemini ne sont pas remesurés.

| Haiku 5.5 | Première série (vérificateur à 0,90, 3 à 6 phrases) | Après corrections (strict, 1 à 6 phrases) |
|---|---|---|
| Résumés obtenus | 47 / 60 | **59 / 60** |
| Résumés non obtenus | 13 | 1 (JSON invalide après relance) |
| Vérifiés au 1er essai | 100 % des obtenus | 53 / 59 (90 %) ; 88 % des 60 |
| Vérifiés après relance | 100 % | 55 / 59 (93 %) ; 92 % des 60 |
| Phrases fautives | 0 % | 8 / 211 (3,8 %), dans 4 résumés non vérifiés |
| Mots par résumé | 95 | 83 |
| Résumés de 1 ou 2 phrases | n. d. (3 phrases au minimum) | 19 / 59 (32 %) : 16 sur 49 sujets multi-articles (dont 8 d'une seule phrase), 3 sur 10 mono-article |
| Coût par résumé obtenu | 0,00055 $ | 0,00060 $ (relances comprises) |
| Latence | 2,6 s | 2,8 s |

Trois réponses ont eu un JSON invalide au premier appel (relancées). Dépense de la seconde série (journal `llm_calls`) : **0,038 $** pour le banc (69 appels, relances comprises ; plafond 0,30 $), plus 0,110 $ de juge de regroupement pour reconstituer la base (935 appels). Mois en cours : environ 1,07 $ (0,92 $ déjà dépensés, la base de dev ayant été recréée) sur un plafond de 2,00 $.

### Lecture humaine (10 résumés, 37 phrases)

Résumés pris un sur six dans l'ordre du fichier de résultats, chaque phrase comparée à sa seule citation (cyber 4, réglementation 4, géopolitique 1, IA 1). Critère : la phrase affirme-t-elle autre chose que ce que dit la citation ?

- **15 phrases sur 37 (41 %) dépassent leur citation** ; 8 (22 %) affirment un fait majeur absent de la citation. Les 22 autres sont fidèles.
- Le schéma est constant : le modèle écrit un fait vrai de l'article mais cite le fragment voisin, qui ne le contient pas. Le vérificateur strict ne voit rien : il prouve que la citation existe dans l'article, pas qu'elle soutient la phrase.
- Exemple 1 (sujet 1927) : la phrase « La CISA a ajouté la faille à son catalogue des vulnérabilités exploitées connues, avec une échéance au 24 décembre 2026 » s'appuie sur la citation « requiring federal agencies to apply the fixes by December 24, 2026 », qui ne dit rien du catalogue KEV ; de même « CVE-2026-0342 » et « SAML » ne figurent pas dans la citation de la phrase suivante.
- Exemple 2 (sujet 2022) : « En novembre 2024, des chercheurs de Microsoft et de l'université de Chicago ont publié DroidSpeak » est cité par « permet à deux modèles de même architecture de partager leur cache d'attention », qui ne contient ni la date, ni les auteurs, ni le nom. Autre cas (sujet 1587) : « Le CISA a ajouté au catalogue KEV la CVE-2026-52910 » est cité par la seule description technique de la faille.
- Défauts bénins relevés : attribution à une source absente de la citation (« Selon CrowdStrike », « Le Centre canadien… »), phrase redondante (sujet 2010 : la 2e phrase répète la 1re « selon l'article en anglais »).

### Conclusion

- **Fiabilité de la forme : nettement meilleure** (59 résumés sur 60 au lieu de 47, relances efficaces), mais le « 100 % vérifié » de la première série tenait à un vérificateur tolérant : à l'état strict, 92 % des résumés sont vérifiés, 3,8 % des phrases sont rejetées, et un résumé sur trois est très court (1 ou 2 phrases, souvent par prudence sur les sujets à plusieurs articles).
- **Haiku 5.5 : confirmé comme défaut pour le coût et la régularité** (0,0006 $ par résumé, 1 échec sur 60, une relance sur 10), **mais pas comme garantie de fidélité**. Le contrôle des citations ne protège pas contre une phrase qui dépasse sa citation (41 % des phrases lues, 22 % pour un fait majeur). Cette mesure vaut pour Haiku seul : les autres candidats ne sont pas remesurés, on ne sait pas s'ils feraient mieux.
- À faire avant de présenter ces résumés comme « sourcés » : consigne qui impose que la citation contienne tous les chiffres, dates, noms et attributions de la phrase, ou second contrôle (juge ou recoupement des nombres et noms propres entre phrase et citation). Lecture sur 37 phrases seulement, par l'agent qui a conduit le banc : taux indicatif.

## Fidélité, deux couches (2026-12-11, troisième série)

Code : contrôle de fidélité phrase ↔ citation en deux couches (couche 1 gratuite : nombres, années, identifiants, noms propres de la phrase présents dans la citation ; couche 2 : juge `mistralai/mistral-small-2603`), une relance, puis **retrait** des phrases encore fautives. Haiku 5.5 seul (`banc_resume.py --modele anthropic/claude-haiku-5.5 --plafond 0.40`), base de dev reconstruite (1 488 articles, 1 121 sujets dont 46 d'au moins 2 articles ; échantillon de 48 sujets multi-articles et 10 mono-article, soit 58 sujets, pas les mêmes que les séries précédentes : comparaison indicative).

| Haiku 5.5 | Après corrections | Fidélité, deux couches |
|---|---|---|
| Résumés obtenus | 59 / 60 | 57 / 58 (1 JSON invalide après relance) |
| Vérifiés au 1er essai | 53 / 59 (90 %) | **10 / 57 (18 %)** |
| Vérifiés au final | 55 / 59 (93 %) | 49 / 57 (86 %) ; fidélité contrôlée pour 57 / 57 |
| Résumés vides (toutes phrases retirées) | n. d. | **8 / 57 (14 %)** |
| Phrases générées (essai conservé) | 211 | 179 |
| Phrases retirées | n. d. (8 fautives gardées) | **86 (48 %)** : citation 10, couche 1 45, couche 2 31 |
| Phrases restantes | 211 (83 mots par résumé) | 93, soit 1,6 par résumé (32 mots) |
| Phrases restantes par résumé | n. d. | 0 : 8, 1 : 22, 2 : 15, 3 : 7, 4 : 5 |
| Coût par résumé obtenu | 0,00060 $ | **0,00116 $** (résumé 0,00099 + fidélité 0,00018, relances comprises) |
| Latence | 2,8 s | 5,0 s |

Les causes de retrait sont celles de l'essai conservé (le décompte par phrase du premier essai n'est pas gardé). Dépense du banc : **0,066 $** (106 appels de résumé 0,056 $, 90 appels de fidélité 0,010 $), plafond 0,40 $ ; 0,01 $ de plus pour rejouer 6 sujets et lire les phrases retirées.

### Lecture humaine

- **10 résumés restants, 24 phrases** (un résumé sur cinq, en partant du 3e, parmi ceux qui ont au moins une phrase ; IA 4, cyber 1, réglementation 4, géopolitique 1). Critère de la première série : la phrase dit-elle autre chose que sa citation ?
- **4 phrases sur 24 (17 %) encore infidèles, toutes mineures** (avant : 41 %, dont 22 % pour un fait majeur) : une attribution absente de la citation (« Selon Chainstack »), « Après l'exploitation » sans appui, « de l'hôpital » ajouté, « cachée » et « assistant » absents de la citation. **0 fait majeur** inventé (avant : 8 phrases sur 37). Lecture sur 24 phrases seulement, par l'agent qui a conduit le banc : taux indicatif, intervalle large.
- **Phrases retirées** : les phrases retirées ne sont pas conservées dans les résultats ; 6 sujets ont été rejoués (nouvel échantillonnage du modèle, donc pas les mêmes phrases), ce qui donne 27 retraits lus. **17 justifiés** (nom, date ou nombre absents de la citation : « CrowdStrike », « CISA », `88 237,40 $` contre « $88K », « 22 octobre » ; citation tronquée à 40 caractères ; fait ajouté) et **10 faux positifs (37 %)** : noms propres ou mots traduits vus comme manquants par la couche 1 (« Première » pour « First Lady », « Noël » pour « Christmas », « PDG » pour « CEO », « service d'authentification » pour « Authentication Service »), et des retraits du juge sur des gloses fidèles (« sans identifiant CVE attribué », « outils d'IA automatisés »). Les nombres écrits en lettres n'ont pas été vus dans cet échantillon.

### Conclusion

- **La promesse « chaque phrase sourcée » est tenue pour l'essentiel** : toute phrase gardée a une citation réelle de l'article, avec ses chiffres, dates et noms, jugée par un autre modèle. Aucun fait majeur sans appui dans les 24 phrases lues ; il reste environ une phrase sur six avec un ajout mineur (attribution, précision de lieu), à décrire comme « sourcée à peu près », pas comme « mot à mot ».
- **Le prix est lourd** : 48 % des phrases sont retirées, 14 % des résumés sont vides, le résumé moyen tient en 1,6 phrase et 32 mots, le coût double (0,0012 $) et la latence aussi (5 s). Seuls 18 % des résumés passent du premier coup. Les faux positifs (37 % des retraits lus) viennent surtout de la couche 1 face aux traductions.
- **Pistes, hors de ce lot** : rendre la couche 1 indifférente aux équivalents traduits (liste de correspondances FR/EN pour les titres et noms courants, ou ne vérifier que les noms propres absents de **toute** la source) ; demander au modèle des citations plus longues et un style plus proche du texte (moins de reformulation, donc moins de retraits) ; afficher un résumé vide comme « pas de résumé sourcé » plutôt que de masquer le sujet. À décider avant la P4.

## Fidélité, couche 1 assouplie (2026-12-11, quatrième série)

Code : la couche 1 ne bloque plus que sur ce qui ne se traduit pas (nombres, années, CVE, CELEX, NOR, versions). Les noms propres absents de la citation deviennent un **indice** transmis au juge (« vérifie en particulier : X, Y ; une traduction est fidèle »), qui décide. Consigne du juge : traduction, reformulation fidèle et sigle équivalent (PDG / CEO) sont fidèles, une attribution, une date, une cause, une conséquence ou un fait ajoutés ne le sont pas. Consigne du résumé : tous les chiffres, dates et identifiants dans la citation ; acteurs nommés comme la citation ou par leur traduction exacte. Haiku 5.5 seul (`banc_resume.py --modele anthropic/claude-haiku-5.5 --plafond 0.30`).

**Échantillon plus petit** : la base de dev a été reconstruite, mais Miniflux n'a créé que 70 flux sur 73 et l'analyse s'est arrêtée avant la fin (3 612 articles collectés, 2 776 rattachés, 34 sujets d'au moins 2 articles). Le banc porte sur **44 sujets** (34 multi-articles, 10 mono-article), pas les 58 de la série précédente : comparaison indicative seulement.

| Haiku 5.5 | Après corrections | Deux couches | Couche 1 assouplie |
|---|---|---|---|
| Résumés obtenus | 59 / 60 | 57 / 58 | **36 / 44** (8 JSON invalides après relance) |
| Vérifiés au 1er essai | 90 % | 18 % | 8 % (3 / 36) |
| Vérifiés au final | 93 % | 86 % | 97 % (35 / 36) |
| Résumés vides | n. d. | 14 % | **3 %** (1 / 36) |
| Phrases générées (essai conservé) | 211 | 179 | 135 |
| Phrases retirées | n. d. | 86 (48 %) | **59 (44 %)** |
| dont citation / couche 1 / couche 2 | n. d. | 10 / 45 / 31 | 5 / **8** / **46** |
| Phrases restantes par résumé | n. d. | 1,6 (32 mots) | 2,1 (46 mots) |
| Coût par résumé obtenu | 0,00060 $ | 0,00116 $ | 0,00147 $ |
| Latence | 2,8 s | 5,0 s | 6,3 s |

Dépense du banc : **0,055 $** (153 appels : résumé 0,045 $, fidélité 0,011 $), plafond 0,30 $. Reconstruction de la base : 0,146 $ de juge de regroupement. Total du mois : environ 1,46 $ avec les 1,26 $ déjà dépensés, sous 2,00 $.

### Lecture humaine

- **10 résumés, 22 phrases restantes** (un résumé non vide sur trois, en partant du 3e). **7 phrases (32 %) infidèles, toutes mineures** : attribution ajoutée (« Selon Max Schrems », « selon Mykhailo Semikin », « Selon le ministère russe de la Défense »), nom et titre ajoutés (« gouverneur Alexander Drozdenko »), précision absente (« trois sites web français », « Après l'exploitation »). Aucun fait majeur inventé. Avant : 17 % (24 phrases) ; la différence n'est pas significative sur si peu de phrases, mais **rien n'indique un gain**, et le juge qui reçoit l'indice n'a pas rattrapé les attributions.
- **10 phrases retirées** (une sur six) : **5 faux positifs (50 %)**, 5 justifiés. Justifiés : citation introuvable, « 12 octobre 2020 » absent, « CrowdStrike » ajouté, « non authentifié » ajouté, CVE absent de la citation. Faux positifs : deux de la **couche 1 sur des dates ISO** (la citation « 2026-12-07 » ne fournissait que l'année, donc « 7 » et « 10 » étaient jugés manquants), trois du juge sur des reformulations fidèles (« date ajoutée » alors que la phrase n'en ajoute aucune, « considère comme faisant partie des efforts de déstabilisation », « après que l'Ukraine a adopté sept réformes » pour « in exchange for Kyiv enacting seven reforms »). Les noms traduits (Première dame, PDG, Noël), cause des faux positifs de la série précédente, ne sont plus retirés par la couche 1 : le but est atteint. Mais le juge prend le relais : 46 retraits de couche 2 au lieu de 31.
- Lecture sur 22 et 10 éléments, faite par l'agent qui a conduit le banc : taux indicatifs, intervalle large.

### Correction faite après la mesure

Les dates numériques d'une **citation** fournissent désormais année, mois et jour (`2026-12-07` appuie « le 7 décembre 2026 ») ; côté phrase, seule l'année reste exigée. Ce correctif est testé mais **non remesuré** : il supprime les faux positifs de couche 1 sur les dates du catalogue KEV (2 sur 10 retraits lus).

### Conclusion

- **Le but est atteint pour la couche 1** : plus de retrait pour un nom traduit, 8 retraits de couche 1 au lieu de 45.
- **Mais le bilan global ne s'améliore pas** : 44 % de phrases retirées (48 % avant), faux positifs toujours élevés (50 % des retraits lus, contre 37 %), infidélité restante 32 % (17 % avant), 8 résumés sur 44 sans JSON valide (1 sur 58 avant ; incident sans lien évident avec le lot, à surveiller), coût et latence en hausse. La moitié des faux positifs vient désormais du juge (Mistral Small), qui retire des reformulations fidèles malgré la consigne, tout en laissant passer des attributions ajoutées : il est à la fois trop sévère et trop lâche, ce qui suggère un juge peu discriminant plutôt qu'une consigne mal réglée.
- **Pistes** : essayer un autre juge de fidélité (un modèle plus fort, mesuré sur les mêmes paires) ; rejouer les 135 paires avec le correctif de dates avant de conclure ; demander au résumeur des phrases plus proches de la citation (moins d'attributions). À décider avant la P4.

## Banc des juges de fidélité (2026-12-11, cinquième série)

Constat de la série précédente : le juge (`mistralai/mistral-small-2603`) retire des reformulations fidèles et laisse passer des attributions ajoutées. Cette série compare quatre juges sur les mêmes paires, avec `banc_fidelite.py`.

### Méthode

- **Jeu de 145 paires** (phrase, citation, langue), dans `worker/outils/resultats/fidelite_paires.json` (ignoré par git) : **120 réelles**, tirées des résultats de la série 4 (les 59 phrases retirées, 40 phrases gardées tirées au hasard) et de la série « après corrections » (21 phrases gardées), plus **15 paires piégées** écrites à la main (attribution ajoutée ×2 et attribution à une agence ×1, date ajoutée ×2, cause ajoutée ×2, conséquence ajoutée ×2, chiffre modifié ×2, négation inversée ×2, acteurs inversés, lieu et bilan ajoutés) et **10 paires fidèles délicates** (traduction EN, DE, ES, sigle PDG/CEO et CFO, Première dame, Noël, passif/actif, négation fidèle, reformulation). Langues des citations : 124 anglais, 15 français, 6 autres (es, ru, ja, pt, de).
- **Étiquettes** : posées à la main, une paire à la fois, selon la consigne du juge : « la citation, seule, soutient-elle tout ce que dit la phrase ; une traduction ou une reformulation fidèle est fidèle ». Règle appliquée : un nom, un titre, une date, un chiffre, une cause ou une attribution absents de la citation rendent la phrase infidèle ; une omission ne la rend pas infidèle. Résultat : **77 infidèles, 68 fidèles**. **25 paires sont douteuses** (attribution minime, « CISA » absente d'une citation de catalogue KEV, reformulation de « in exchange for »…) : chaque mesure est donnée sur les 145 paires, puis sur les **120 paires sûres**.
- **Étiquettes revues une fois, après coup** : après la première passe, 8 étiquettes (lieu, nom d'entreprise ou de personne absents de la citation) ont été corrigées, car je les avais laissées fidèles alors que j'avais jugé infidèles des cas identiques ailleurs. Je connaissais alors les désaccords de Sonnet : **cette révision a pu l'avantager**, ce qu'atténue la colonne « sûres » (ces 8 paires y sont douteuses, sauf deux).
- **Conditions réelles** : `juger_fidelite` du module de production, un appel par groupe (un groupe = un résumé, 57 groupes de 1 à 5 paires ; les paires manuelles sont groupées par 5), indices de noms propres absents (`noms_absents`), `max_tokens` 800, raisonnement en mode auto. Une paire dont la couche 1 aurait déjà retiré la phrase est quand même jugée. Un groupe en échec n'est pas rejoué : le taux d'échec fait partie du résultat.
- **Candidats** (prix OpenRouter du jour, entrée/sortie par million de jetons) : `mistralai/mistral-small-2603` (0,15/0,60, actuel), `openai/gpt-5.4-mini` (0,75/4,50), `google/gemini-3.8-flash` (0,825/4,125, le Flash complet le plus récent), `anthropic/claude-sonnet-5.5` (2/10). Aucun modèle chinois.
- **Coût par résumé** : coût mesuré par appel × 1,5 appel par résumé (journal de dev : 67 appels de fidélité pour 44 résumés, relance comprise). Les groupes du banc ont 2,5 paires en moyenne, un peu plus que les appels réels (environ 2) : légère surestimation.

### Résultats

| Juge | Paires jugées | Accord | Rappel des infidèles | Faux retraits | Pièges | JSON invalides | Coût par résumé | Latence par appel |
|---|---|---|---|---|---|---|---|---|
| Mistral Small 2603 (actuel) | 145 | 70 % | **77 %** (60 / 77) | **37 %** (25 / 68) | 15 / 15 | 0 / 57 | 0,0002 $ | 0,9 s |
| GPT-5.4 mini | 145 | 76 % | 61 % (47 / 77) | 7 % (5 / 68) | 14 / 15 | 0 / 57 | 0,0011 $ | 1,0 s |
| Gemini 3.8 Flash | 28 (14 groupes) | 100 % | 100 % (n. s.) | 0 % (n. s.) | n. d. | **3 / 14** | 0,0048 $ | 7,8 s |
| **Claude Sonnet 5.5** | 142 | **94 %** | **96 %** (74 / 77) | **9 %** (6 / 66) | **15 / 15** | 1 / 57 | 0,0055 $ | 2,3 s |

Sur les 120 paires sûres : Mistral accord 71 %, rappel 82 %, faux retraits 38 % ; GPT-5.4 mini 88 %, 77 %, 3 % ; Sonnet **96 %**, **98 %** (1 infidèle ratée), 5 %.

- **Mistral** : il détecte les pièges écrits à la main (15 / 15), mais rate 18 infidèles réelles, surtout des attributions (« Selon noyb », « Selon Max Schrems », un nom de gouverneur), et retire plus d'une paire fidèle sur trois.
- **GPT-5.4 mini** : peu de faux retraits, mais il laisse passer 30 infidèles sur 77, les mêmes attributions et noms ajoutés : trop indulgent pour le critère principal.
- **Gemini 3.8 Flash** : arrêté à 14 groupes sur 57 pour le plafond de dépense. Trois groupes sur quatorze finissent en JSON invalide : la sortie atteint 793 jetons sur 800 (`max_tokens`, le modèle raisonne ou bavarde), appels les plus lents (7,8 s) et aussi chers que Sonnet. Ses 11 réponses sont toutes justes (28 paires), mais l'échantillon est trop petit et facile (premiers groupes) pour le comparer ; son coût et son taux d'échec le disqualifient de toute façon.
- **Sonnet 5.5** : rate 3 infidèles sur 77 et 6 fidèles sur 66. Il est le seul à repérer les attributions ajoutées, les noms de personnes ou d'organisations absents de la citation, et les « but » ajoutés (« afin de détecter… »). Ses faux retraits viennent de deux sources : une phrase qui précise un sujet que la citation laisse implicite (« l'entreprise » pour « Revenue doubled ») et des cas à étiquette douteuse.
- **Erreurs communes à tous les juges** : 2 paires seulement (54 : « après que l'Ukraine a adopté sept réformes » pour « in exchange for … enacting seven reforms », jugée infidèle par tous ; 63 : « Selon noyb », jugée fidèle par tous). Ce n'est pas la consigne qui est en cause : les écarts viennent du modèle.

**Biais** : Sonnet 5.5 est de la **même famille** que le résumeur (Haiku 5.5). Un juge de la même famille peut être plus indulgent envers le style de son résumeur ; ce n'est pas ce qu'on observe ici (il est le plus sévère des quatre, et l'écart de rappel avec les autres porte sur des ajouts factuels), mais le jeu de paires vient de Haiku et ne permet pas de l'exclure. La seule garantie d'indépendance de famille aurait été GPT-5.4 mini, dont le rappel (61 %) ne suffit pas.

### Choix

**`anthropic/claude-sonnet-5.5`** devient le défaut de `LLM_MODELE_FIDELITE` (config, `compose.yaml`, `deploy/prod/compose.yaml`, `.env.example`) : meilleur rappel des infidèles (96 %, 98 % sur les paires sûres), faux retraits divisés par quatre par rapport à Mistral (9 % contre 37 %), tous les pièges détectés. Le coût passe de 0,0002 à **0,0055 $ par résumé** : avec le résumé (environ 0,001 $), un résumé complet coûte environ **0,0065 $**, soit **0,65 $ par mois pour 100 résumés** et **1,95 $ pour 300**. À comparer au budget mensuel de 2,20 $ : à ce prix, la fidélité représente 85 % de la dépense ; à surveiller dès que le volume de résumés de la P4 sera connu (repli possible : GPT-5.4 mini, 5 fois moins cher, au prix d'un rappel de 61 %).

### Consigne

Une ligne ajoutée à la consigne du juge : « UN SEUL objet JSON, sans texte avant ni après, sans second objet ni correction » et « manque » en une phrase courte. Elle vise les JSON invalides de Sonnet (voir ci-dessous). Mistral, GPT et Gemini ont été mesurés avant cet ajout ; Sonnet a été mesuré avant (3 groupes invalides sur 57), puis les 3 groupes ont été rejoués avec la nouvelle consigne (2 valides, 1 invalide) : **1 groupe sur 57 reste invalide**, soit un résumé non contrôlé sur cinquante, ce qui est trop peu pour conclure sur l'effet de la ligne. La consigne n'a pas été autrement modifiée : aucune erreur n'est commune à tous les modèles.

### Les 8 JSON invalides de la série 4 : cause

Le journal `llm_calls` de la base de dev montre que **les 8 résumés sans JSON valide sont des sujets dont les articles n'ont aucun texte** (`contenu` vide : titres seuls, 6 sur 8 viennent du blog d'OpenAI, dont les flux ne donnent que le titre ; un titre fait 19 à 53 caractères). L'entrée de l'appel n'a alors que 1 050 à 1 080 jetons, la sortie 31 à 179 jetons : le modèle répond, à raison, **zéro phrase** (« phrases » vide, ou du texte libre qui s'en excuse), et la validation « 1 à 6 phrases » refuse la réponse. Le client relance une fois : même réponse, deux appels payés pour rien. Aucun lien avec `max_tokens` (sortie très inférieure à 1 500), avec le lot ou avec le juge de fidélité : le défaut venait des données.

**Correctif** (`resume.py`) : `resumer` lève `ValueError` **avant tout appel** quand aucun des articles n'a de texte, comme pour un sujet sans article (test `test_sujet_sans_texte_leve_avant_tout_appel`). L'appelant décide quoi afficher (P4 : « pas de résumé sourcé » ; le titre de l'article suffit). `banc_resume.py` n'attrape que `LlmError` : il faudra y ajouter `ValueError` pour que le banc saute ces sujets au lieu de s'arrêter.

Autre cause de JSON invalide, propre au **juge de fidélité** Sonnet : le raisonnement ne peut pas être coupé, le modèle laisse parfois ses brouillons dans la réponse (deux objets JSON de suite, « Correction : je rends le verdict final propre… », ou du texte avant le JSON) ; `json.loads` refuse (« Extra data », « Expecting value »). Constaté 3 fois sur 57 groupes avant la consigne, 1 sur 3 après. Un décodeur tolérant dans `llm.py` (prendre le dernier objet JSON complet) réglerait le reste, mais `llm.py` n'est pas dans ce lot.

### Limites

- **Étiquettes posées par une seule personne** (l'agent qui conduit le banc), sans second avis ; 25 paires douteuses ; 8 étiquettes révisées après avoir vu les verdicts de Sonnet (voir Méthode).
- **Jeu non représentatif** : les phrases viennent d'un seul résumeur (Haiku 5.5), et les phrases retirées sont sur-représentées (59 sur 120), d'où 53 % d'infidèles alors que la lecture de la série 4 en donnait 32 % parmi les phrases gardées. Rappel et faux retraits sont fiables, l'exactitude globale ne se transpose pas.
- Gemini 3.8 Flash n'a été mesuré que sur 14 groupes (plafond). Un seul passage par modèle (`temperature` à 0, mais Sonnet n'est pas déterministe : le même groupe a échoué puis réussi).
- Les 3 groupes de Sonnet rejoués ont une nouvelle consigne ; les autres candidats n'ont pas été rejoués avec elle.
- Le jeu et les verdicts ne sont pas versionnés (extraits d'articles) ; `banc_fidelite.py --agreger` recalcule les tableaux.

### Dépense

**0,35 $** pour ce banc (Sonnet 0,23 $, Gemini 0,05 $, GPT-5.4 mini 0,04 $, Mistral 0,01 $, sondes et diagnostic 0,02 $), plafond 0,40 $. Une première exécution en parallèle a été arrêtée par le plafond : le plafond est calculé sur la dépense globale du mois, pas par processus ; les modèles ont été relancés l'un après l'autre.

## Rodage en production (2026-12-28)

La dépense réelle dépassait le plafond : environ 1,5 $ par jour, pour 10 $ par mois. Mesure sur 18 h de production, par tâche :

| Tâche | Modèle | Coût sur 18 h |
|---|---|---|
| `fidelite` (juge) | `anthropic/claude-sonnet-5.5` | 0,889 $ |
| résumés | `anthropic/claude-haiku-5.5` | 0,133 $ |
| relecture | `openai/gpt-5.4-mini` | 0,089 $ |
| juge de regroupement | `mistralai/mistral-small-2603` | 0,046 $ |
| tri | `anthropic/claude-haiku-5.5` | 0,011 $ |

Le juge de fidélité pèse près de 70 % de la dépense. Par ailleurs, 69 % des appels de résumé portent sur des sujets d'un seul article.

Mini-banc du juge sur 19 sujets réels, soit 62 paires phrase/citation :

| Juge | Phrases infidèles | Accord avec Sonnet | Coût |
|---|---|---|---|
| `anthropic/claude-sonnet-5.5` | 21 | n. a. | 0,0713 $ |
| `google/gemini-3.1-flash-lite` | 17 | 87 % (6 infidèles manquées, 2 fausses alertes) | 0,0071 $ |
| `mistralai/mistral-small-2603` | 36 (20 fausses alertes) | n. d. | 0,0032 $ |

Mistral Small est rejeté : trop sévère.

### Décision

- **Juge de fidélité et relecture sur `google/gemini-3.1-flash-lite`** (`DEFAULT_MODELE_FIDELITE` et `DEFAULT_MODELE_RELECTURE`). Le coût du juge est divisé par dix. Le résumeur reste Haiku (Anthropic) et les deux contrôles viennent d'une autre famille.
- **Pas de résumé pour un sujet d'un seul article, sauf s'il est urgent** : réglage `RESUME_MIN_ARTICLES` (défaut 2, modifiable sans nouvelle version). L'urgence est celle de la diffusion : criticité calculée, ou, sans criticité, urgence signalée par le tri. Avec `RESUME_MIN_ARTICLES=1`, on retrouve le comportement précédent.

### Limite

L'accord de 87 % porte sur 62 paires seulement. Le juge laisse passer environ 3 infidèles sur 10 de celles que Sonnet trouvait (6 sur 21). Quelques phrases infidèles de plus peuvent donc rester dans les résumés. Le choix accepte ce risque pour tenir le plafond mensuel. Si la fidélité se dégrade, `LLM_MODELE_FIDELITE` permet de revenir à Sonnet sans nouvelle version.
