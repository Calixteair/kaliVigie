# P2 — réglage du regroupement en sujets

Mesures sur 2 505 articles réels (73 sources, 4 packs, collecte du 2026-12-09) avec `multilingual-e5-small` int8.

## Méthode

1. `analyse` une première fois : embeddings et entités de tous les articles.
2. Pour chaque seuil : `analyse --reinitialiser --oui` (vide les sujets, garde embeddings et entités), puis `analyse` avec `SEUIL_SIMILARITE`, puis `python worker/outils/eval_regroupement.py` (lecture seule : tailles, plus gros sujets, échantillon de 100 articles, graine 42).
3. Jugement manuel de l'échantillon : mauvais rattachement = l'article ne parle pas du même événement ou du même fait précis que le reste du sujet (« même thème » ne suffit pas).

## Trois défauts trouvés avant le seuil

- **Fenêtre calculée sur `now()`** : un rattrapage d'archives (blog Anthropic depuis 2023) chaînait des années d'articles dans un seul sujet. Corrigé : date de publication, traitement chronologique.
- **Motifs de packs comme entités fortes** : « Claude Opus », « GPT-4 » rattachaient directement un article à 3 sujets sans regarder la similarité. Seuls `cve`, `celex`, `nor` rattachent désormais seuls.
- **Cosinus tassés** : 0,80 à 0,87 entre textes sans rapport, et même des paires sans rapport à 0,90-0,92 (voisins les plus proches d'articles tirés au hasard). Aucun seuil brut ne sépare. Retirer la moyenne du corpus étale l'échelle : paires du même fait à 0,60-0,70, sans rapport sous 0,50.

## Balayage

Cosinus brut (`CENTRER_CORPUS=0`), fenêtre par date et entités corrigées :

| Seuil | Sujets | Singletons | Plus gros sujet |
|---|---|---|---|
| 0,82 (ancien défaut) | 55 | 45 % | 638 |
| 0,86 | 167 | 66 % | 540 |
| 0,88 | 362 | 73 % | 490 |
| 0,89 | 572 | 80 % | 464 |
| 0,90 | 886 | 85 % | 416 |
| 0,91 | 1 330 | 88 % | 329 |
| 0,92 | 1 902 | 91 % | 119 |
| 0,94 | 2 236 | 95 % | 57 |

Au brut, l'échantillon est dominé par de gros sujets « thème » (toute la production d'un éditeur, tous les avis CERT) : la grande majorité des rattachements est mauvaise jusqu'à 0,92 (relevé fait à 0,92 avant la correction des entités : plus de la moitié).

Cosinus recentré (défaut), cyber à 0,85 pour les seuils ≥ 0,60 :

| Seuil | Sujets | Singletons | Plus gros sujet | Mauvais rattachements (échantillon 100) |
|---|---|---|---|---|
| 0,40 | 1 199 | 76 % | 148 | non jugé (clusters « thème ») |
| 0,50 | 1 790 | 85 % | 46 | non jugé |
| 0,55 | 1 956 | 88 % | 18 | ~40 % |
| 0,60 | 2 114 | 91 % | 15 | non jugé |
| 0,65 | 2 222 | 93 % | 15 | ~28 % |
| **0,72** | 2 323 | 96 % | 15 | ~35 % |
| 0,78 | 2 377 | 97 % | 15 | ~38 % |

(Les séries 0,55 à 0,65 ont été mesurées avec un seuil cyber de 0,70 à 0,78, la série 0,72/0,78 avec 0,85 ; l'échantillon porte sur les couples article-sujet, il surpondère donc les gros sujets.)

## Résultat et limites

**L'objectif de 10 % de mauvais rattachements n'est pas atteint** : aucun seuil testé ne descend sous ~28 %, et monter le seuil ne fait que transformer les sujets en singletons (96 % à 0,72). Le défaut est donc 0,72, choisi comme compromis (plus gros sujet de 15 articles, plus de dérive thématique), pas comme réglage validé.

Causes restantes :
- Centroïde moyen : un sujet qui grossit attire tout ce qui ressemble à sa « moyenne thématique » (dérive).
- Titres au gabarit commun : `X security advisory (AV26-nnnn)`, `Bulletin d'actualité CERTFR-…`, `Regulation: Regulatory Article (RA) …`, `ISC Stormcast For <jour>`, `datasette 1.0aNN` : même forme, faits différents. Le seuil par pack (cyber 0,85, `packs/cyber.yaml`) n'y suffit pas.
- Un sujet fourre-tout de la presse FR généraliste (ancré sur « Tesla FSD : la France change d'avis… ») qui agrège Intermarché, EPR2, WhatsApp.
- Géopolitique : non traitée à part, pas de seuil spécifique mesuré.

Bons rattachements typiques : « AfD takes power in Saxony-Anhalt » / « L'AfD prend le pouvoir en Saxe-Anhalt » (FR/EN) ; « Projectile damages Riyadh's Kingdom Centre… » ; « Persio Maldonado… » (ES, 3 sources) ; DoorDash et le même incident vu par trois médias.
Mauvais : « Multiples vulnérabilités dans Xen » avec « …dans GitLab » ; « Meeting with young scientists… » avec « Meeting of the Board of Trustees… » ; « Comment précommander la peluche du loup d'Intermarché » avec « Tesla FSD : la France change d'avis ».

Pistes : comparer à l'article le plus proche du sujet plutôt qu'au centroïde (ou fixer le centroïde sur les 3 premiers articles) ; neutraliser les numéros et dates des titres avant l'embedding ; un modèle plus fort (e5-base) ; relire cet échantillon avec `eval_regroupement.py` après chaque changement.

## Performance

2 505 articles : 10 min 42 s en conteneur, chargement du modèle compris (~0,26 s par article, soit ~6,5 min pour 1 500). Avec les embeddings déjà en base, un passage complet de regroupement prend 12 à 15 s.

**Mémoire** (2026-12-10, image construite, conteneur `--memory 1536m --memory-swap 1536m --cpus 1`, comme la prod ; 500 textes de 2 600 caractères, tous tronqués à 512 jetons : le pire cas, les articles réels sont plafonnés à ~1 500 caractères de contenu). Pic = `memory.peak` du cgroup (inclut le modèle mappé) ; le modèle chargé seul pèse ~530 Mo.

| `TAILLE_LOT` | Pic | Durée (500 textes) |
|---|---|---|
| 32 | **tué par le noyau (OOM, plafond 1 536 Mo)** | n/a |
| 16 | 1 099 Mo | 132 s |
| 8 | 1 046 Mo | 123 s |
| 4 | 758 Mo | 110 s |

**Retenu : 8.** 16 passe de peu (92 % de 1,2 Go) et ne gagne rien en débit ; 8 laisse ~15 % de marge sous 1,2 Go sur le pire cas. 4 est plus économe encore (758 Mo) et plus rapide sur 1 CPU : à prendre si un autre texte plus gourmand apparaît. Le lot de 32 d'origine aurait tué le worker en prod sur un lot d'articles longs. `compose.yaml` (dev) pose les mêmes `mem_limit` et `cpus` que la prod pour que ça se voie en dev.

## Hybride : candidats locaux, juge LLM

Mesures sur 1 500 articles réels (collecte du 2026-12-10, mêmes embeddings, `analyse --reinitialiser --oui` entre les essais), échantillon de 100 couples article-sujet (graine 42), jugé à la main avec le même critère (même fait précis).

**Méthode.** Entités fortes `cve`/`celex`/`nor` : rattachement sans LLM. Sinon les 3 meilleurs sujets par similarité recentrée, comparée au centroïde **et** à l'article le plus proche (maximum). Sous `SEUIL_CANDIDAT` (0,5) : nouveau sujet. Au-dessus : le juge (`juge.py`) voit l'article, le titre des candidats et leurs 3 titres les plus récents, et répond `{"choix": n|null}`. `SEUIL_AUTO` reste à 1,0 (raccourci désactivé : non balayé, aucune preuve de fiabilité). Sans LLM (clé absente, plafond, erreur) : seuil local 0,72, compté dans `replis`.

**Changements décisifs.** Le prompt strict (« même fait précis », failles différentes = non, doute = null) et surtout `MAX_FORTS` abaissé de 5 à 2 : une revue de presse citant 4 CVE de 3 éditeurs rattachait à tous leurs sujets et les fusionnait via `sujet_entites` (cascade Fortinet / F5 / Palo Alto).

| Configuration | Sujets | Singletons | Mauvais rattachements (échantillon) | Appels LLM | Coût |
|---|---|---|---|---|---|
| Local seul (0,72), MAX_FORTS 5 | 1 367 | 96 % | ~47 % (bulletins CERT-FR en vrac) | 0 | 0 |
| Hybride, premier prompt, Mistral Small | 1 414 | 97 % | ~34 % | 397 | 0,030 $ |
| Hybride, prompt strict, MAX_FORTS 5 | 1 438 | 98 % | ~37 % | 396 | 0,031 $ |
| **Hybride, prompt strict, MAX_FORTS 2, Mistral Small 2603** | 1 442 | 98 % | **~22 %** | 403 | 0,031 $ |
| Idem avec Claude Haiku 5.5 | 1 426 | 97 % | comparable (~20-25 %) | 303 + 3 JSON invalides | 0,058 $ |

**Modèle retenu : `mistralai/mistral-small-2603`** (0,15 / 0,60 $ par million de jetons) : deux fois moins cher que Haiku 5.5 à qualité équivalente sur cet échantillon, aucune réponse JSON invalide sur ~1 200 appels, ~0,8 s par appel. Non chinois. Gemini Flash Lite n'a pas été essayé (budget de tours).

**Coût.** ~400 appels pour 1 500 articles, soit ~0,02 $ pour 1 000 articles collectés. Tous domaines confondus (volume du corpus d'essai, environ 1 500 articles par jour de collecte initiale, bien moins en régime établi), l'ordre de grandeur reste sous 1 $/mois, très loin du plafond de 10 $.

**Limites.** L'objectif de 10 % n'est pas atteint (~22 %, jugement manuel, un seul évaluateur). Le reste vient d'un gros sujet Microsoft/Exchange/.NET où des articles sur des failles différentes partagent un CVE (rattachement par entité, sans juge) et d'avis éditeurs génériques. Pistes : faire valider par le juge les rattachements par CVE quand l'article n'est pas le seul à le citer, ne pas fusionner les `sujet_entites` d'un sujet mixte, essayer Gemini Flash Lite. `SEUIL_CANDIDAT` n'a été essayé qu'à 0,5 (le LLM écarte déjà la plupart des candidats : ~27 % des articles passent au juge, ~13 % seulement sont rattachés).

### Entités fortes validées par le juge, et rappel (2e série)

Nouvelle collecte de 1 604 articles (2026-12-10, avec le connecteur de CVE), mêmes embeddings, `MAX_FORTS = 2`, prompt strict, `SEUIL_CANDIDAT` 0,5. Variante testée : un rattachement par CVE/CELEX/NOR passe aussi par le juge, sauf si le sujet n'a qu'une seule entité forte et que l'article partage exactement celle-là (`JUGE_ENTITES=1`, défaut).

Deux mesures, jugées à la main par un seul évaluateur : **mauvais rattachements** (échantillon de 100 couples, graine 42) et **doublons ratés** (50 articles seuls, graine 42, `eval_regroupement.py --singletons 50` : 3 voisins les plus proches de chacun ; raté = un sujet du même fait précis existait dans la fenêtre).

| Configuration | Sujets | Plus gros | Mauvais rattachements | Doublons ratés (sur 50 singletons) | Appels | Coût |
|---|---|---|---|---|---|---|
| Avant : entités directes, Mistral Small 2603 | 1 538 | 19 | ~22 % | 6/50 (12 %) | 474 | 0,038 $ |
| **Après : entités validées, Mistral Small 2603** | 1 548 | 8 | **~13 %** | 7/50 (14 %) | 491 | 0,039 $ |
| Après, Gemini 3.1 Flash Lite | 1 462 | 17 | ~27 % | non jugé | 496 | 0,034 $ |

- Faire valider les rattachements par entité réduit nettement les mauvais rattachements (22 à 13 %) : le sujet Microsoft/Exchange/.NET qui agglomérait des failles distinctes sur un CVE commun est éclaté (plus gros sujet 19 à 8). Les doublons ratés ne bougent pas (6 et 7 sur 50, dans le bruit de l'échantillon).
- Doublons ratés typiques, des deux séries : traductions FR/EN du même document (`Mobile phones : Threat landscape` / `Téléphones mobiles : État de la menace`, `Panorama de la cybermenace 2024` / `Cyber Threat Overview 2024`), reprises d'une même dépêche par un autre média (budget ukrainien 2027, filles afghanes de sixième, MOU Anthropic / Royaume-Uni). Le candidat était souvent à 0,7 à 0,78 : à ce niveau le juge dit non, ou le sujet n'est pas dans les 3 premiers. Piste : titre normalisé (retrait des numéros et dates) avant l'embedding, ou un candidat de plus.
- Gemini 3.1 Flash Lite rattache beaucoup plus (1 462 sujets) et sur-fusionne : séries « Putin » (conférence de fin d'année, réunion avec l'état-major), rencontres d'Araghchi, avis éditeurs. Il coûte autant que Mistral (0,034 $ contre 0,039 $). **Mistral Small 2603 reste le modèle retenu.**
- Coût : ~490 appels pour 1 600 articles, soit environ 0,024 $ pour 1 000 articles collectés ; dépense de cette série 0,111 $ (A 0,038, B 0,039, C 0,034) sur le plafond de 0,30 $.
- L'objectif de 10 % de mauvais rattachements est approché (~13 %), pas atteint. Limites : un seul évaluateur, échantillons de 100 et de 50 (±5 points), échantillon par couples qui surpondère les gros sujets, évaluateur non aveugle à la configuration.
