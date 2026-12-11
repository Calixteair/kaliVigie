# Packs de domaine

Un fichier YAML par domaine : `cyber`, `ia`, `geopolitique`, `reglementation`, `fuites`. Le worker les lit au démarrage puis toutes les heures (`sync_packs`), crée les sources en base et les flux dans Miniflux. Le format de référence est dans `docs/p1-contrat.md`.

## Format

```yaml
id: cyber                  # [a-z0-9_]+, identique au nom du fichier
nom: Cybersécurité
version: 1
description: Une phrase.
fenetre_jours: 14          # fenêtre de regroupement en sujets
exige_origine: false       # true : chaque source doit avoir `origine` (géopolitique)
sources:
  - nom: CERT-FR, alertes
    url: https://www.cert.ssi.gouv.fr/alerte/feed/
    niveau: officiel       # officiel | référence | média | blog | communauté
    primaire: true         # source émettrice du fait ; défaut false
    origine: null          # texte libre, obligatoire si exige_origine (libellés : voir plus bas)
    langue: fr
    groupe: null           # propriétaire ou groupe de média commun à plusieurs sources
    http_autorise: false   # true : accepte une URL http:// (flux sans https)
  - nom: CISA KEV
    connecteur: cisa_kev   # cisa_kev | eurlex | hibp | jorf ; absent = flux RSS/Atom
    url: https://...
    parametres: {}         # propre au connecteur
entites:
  regex: ['CVE-\d{4}-\d{4,7}']
  liste: [Fortinet, Ivanti]
nouveau_si: [correctif publié]
urgent_si: "texte libre"
```

Règles : URL en `https://`, ou `http://` seulement avec `http_autorise: true` (flux qui ne répond pas en https, à justifier en commentaire) ; une même URL dans plusieurs packs doit garder exactement les mêmes attributs (`nom`, `niveau`, `primaire`, `origine`, `langue`, `connecteur`, `parametres`, `groupe`, `http_autorise`) ; une clé inconnue est refusée. Mettre l'URL finale canonique (après redirections : `curl -sIL`), pas un alias que Miniflux réécrit.

Niveaux : `officiel` = autorité émettrice ; `référence` = organisme ou média spécialisé de référence ; `média` ; `blog` ; `communauté`. `primaire: true` seulement quand la source est l'émetteur du fait (pas quand elle le relaie).

## Ajouter une source

1. Tester le flux (ci-dessous).
2. Ajouter l'entrée dans `sources:` du pack, avec un niveau honnête.
3. En géopolitique, renseigner `origine` selon la règle ci-dessous, et `groupe` pour tout média d'État ou public.
4. Valider : `worker/.venv/bin/python -c 'import yaml,sys; yaml.safe_load(open(sys.argv[1]))' packs/<id>.yaml`. Le chargeur (`load_packs`) refuse le reste.

Règle ReDoS : chaque regex d'`entites.regex` s'exécute sur du texte venu du web ; elle doit finir en moins de 100 ms sur des répétitions de plus de 20 000 caractères (`worker/tests/test_packs.py` le vérifie sur les vrais packs) : pas de quantificateurs imbriqués ni d'alternatives qui se recouvrent.

Retirer une source du YAML la désactive (jamais supprimée en base).

## Fuites de données

Le pack `fuites` suit les fuites par des sources publiques qui **parlent** des fuites : Have I Been Pwned, DataBreaches.net, la presse, la CNIL, et des trackers de revendications (ransomware.live, BonjourLaFuite). **Jamais** un forum de fuite, une place de marché ni un site qui héberge les données volées, même pour les consulter : on ne référence que des sources qui décrivent la fuite sans la diffuser.

- Have I Been Pwned (`niveau: référence`, `primaire: true`, `groupe: Have I Been Pwned`) vérifie les fuites avant de les lister : c'est la confirmation la plus forte. Il est lu par le connecteur `hibp` (API publique `https://haveibeenpwned.com/api/v3/breaches`, sans clé) : le flux RSS est trop pauvre. Ne pas changer le `groupe` : `criticite.GROUPE_HIBP` en dépend. Détails : `docs/connecteurs.md`.
- Une revendication (ransomware.live, BonjourLaFuite) est **non vérifiée** : `niveau: communauté`, `primaire` absent, donc fiabilité `rouge` quand elle est seule.
- Un tracker sans flux RSS ni API publique reste en commentaire YAML « à surveiller, pas de flux » (FrenchBreaches).
- La règle d'urgence est dans `docs/p4-contrat.md` (« Fuites de données »). Le `groupe` Have I Been Pwned est lu par le code (`criticite.GROUPE_HIBP`) : ne pas le renommer sans l'adapter.

## Libellés d'`origine` (géopolitique)

Une seule règle pour toutes les sources, `<catégorie> <pays>` (code ISO à deux lettres) :

| Libellé | Sens |
|---|---|
| `officiel <pays>` | gouvernement, ministère, présidence |
| `ONU` | organisations des Nations unies |
| `agence d'État <pays>` | agence de presse contrôlée par l'État |
| `média d'État <pays>` | contrôle gouvernemental de la ligne éditoriale (ex. Global Times, Al Jazeera) |
| `média public <pays>` | financement public sans contrôle éditorial gouvernemental direct (France 24, RFI, BBC, RFE/RL) |
| `média privé <pays>` | capitaux privés |
| `OSINT` | enquête en sources ouvertes |
| `think tank <pays\|INT>` | centre d'analyse, `INT` si international |

`groupe` nomme le propriétaire commun (France Médias Monde pour France 24 et RFI) : il sert à ne pas compter deux sources d'un même groupe comme des confirmations indépendantes. À renseigner pour chaque média d'État ou public.

## Indépendance des sources

Deux sources comptent pour une seule confirmation quand elles ont la même clé : leur `groupe` s'il est renseigné, sinon l'hôte de leur URL (sans `www.`). Pour les hôtes d'agrégation (`feeds.feedburner.com`, `raw.githubusercontent.com`, `*.substack.com`, `news.google.com`), la clé est l'hôte suivi du premier segment du chemin (`feeds.feedburner.com/thehackersnews`) : les flux d'éditeurs différents ne se confondent pas. La liste est la constante `HOTES_AGREGATION` de `worker/kalivigie_worker/fiabilite.py`.

Renseigner `groupe` dès que deux sources ont le même propriétaire ou la même autorité, même sur des hôtes différents : sources passées par FeedBurner (BleepingComputer, The Hacker News), administration commune (Maison-Blanche et Département de la Défense US : « Gouvernement US » ; FCDO et MoD : « Gouvernement UK »), même éditeur (Anthropic, Google, Euractiv, Commission européenne).

## Géopolitique : une seule partie

Dans un pack avec `exige_origine: true`, toute source rattachée à un pays (officielle, agence ou média d'État, média public ou privé) parle pour ce pays ; ONU, OSINT et think tanks n'ont pas de camp. Si toutes les sources viennent du même pays, le sujet est plafonné à `orange` (« une seule partie s'exprime (sources XX) »). Une source primaire officielle d'un camp ne suffit pas pour la fiabilité `verte`. Il faut en plus une source de niveau `référence`, une source de l'ONU ou une source officielle d'un autre camp (un simple média d'un autre pays qui relaie l'affirmation ne la confirme pas). Sinon le sujet reste `orange` (« affirmé par une partie, non confirmé de façon indépendante »). Un libellé d'`origine` hors du vocabulaire ci-dessus est signalé en avertissement dans les journaux du worker.

Sanctions de l'UE : au 2026-12-07, l'absence de sanctions visant les médias d'État du pack n'a pas été vérifiée sur une source ; ne pas l'affirmer et la revérifier (EU Sanctions Map) à chaque ajout.

## Tester un flux

```sh
curl -sL --compressed -m 20 -A "Mozilla/5.0" <url> | head -c 600
```

Il faut une balise `<rss` ou `<feed` et des entrées datées de moins de 30 jours. Un `Access Denied`, `Just a moment` (Cloudflare) ou une page HTML signifie que le flux est bloqué : ne pas l'ajouter. Certains serveurs (ONU, DeepMind) répondent en gzip même sans demande, d'où `--compressed`.

## Flux connus comme inutilisables (testés le 2026-12-07)

CISA (tous les RSS), mid.ru, president.gov.ua, mod.gov.ua, elysee.fr, state.gov, diplomatie.gouv.fr, defense.gouv.fr, ANSSI/cyber.gouv.fr, Arcep, ENISA, ISW, IFRI, Guardian, Anthropic (flux officiel natif), Meta AI, Apollo Research, UK AISI, Contexte : bloqués ou sans flux. OWASP GenAI (dernier article > 30 jours), Légalis, Autorité de la concurrence : inactifs. À retester de temps en temps.

## Connecteurs

`cisa_kev`, `eurlex` et `jorf` ne sont pas des flux RSS : `url` est l'endpoint, lu par le worker (`python -m kalivigie_worker connectors`, toutes les heures dans `run`). `parametres` :

- `eurlex` : `eurovoc` (identifiants de concepts EuroVoc, entre guillemets : `["3030"]`), `celex_prefixes` (défaut `["3"]`, actes en vigueur). Sans `eurovoc`, 10 concepts par défaut (IA, données, cyber, télécoms).
- `jorf` : `mots_cles` (filtre sur le titre, remplace la liste par défaut), `natures` (`LOI`, `DECRET`...; vide = toutes). Source : open data DILA.
- `cisa_kev` : aucun.
- Tous : `echeance_secondes` (optionnel, défaut 300), durée maximale d'un passage pour la source.

Détails : `docs/connecteurs.md`.
