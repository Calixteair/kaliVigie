# Prototype kaliVigie

Prototype HTML interactif du brief `docs/p6-brief.md`. Aucun framework, aucun CDN, polices auto-hébergées.

## Lancer

```
cd prototype && python3 -m http.server 8791   # puis http://127.0.0.1:8791/
```

Les données viennent de `donnees/sujets.json`, absent du dépôt (extraits d'articles). Pour le produire (domaine Fuites compris, il faut avoir lancé `migrate`, `sync`, `ingest`, `analyse` puis l'évaluation de la fiabilité et de la criticité du worker) :
`docker compose start db`, puis `worker/.venv/bin/python prototype/exporter.py`, puis `docker compose stop`.

Le bouton « Démo » (en haut à droite) ouvre le menu : états (vide, chargement, erreur, premier lancement, tout trié), thème, police, cas limites. Tout est aussi réglable par l'URL : `?etat=vide`, `?theme=sombre`, `?police=schibsted`, `?cas=1`, `?detail=<id>`, `#reglages`. Les tris sont gardés dans `localStorage` (« Remettre les tris à zéro » dans le menu).

Clavier : `/` ou `Ctrl+K` recherche rapide, `f` panneau de filtres, `j`/`k` ou flèches, `Entrée` ouvre le détail, `l` lu, `p` plus tard, `x` pas intéressé, `u` annuler, `0` à `4` domaines, `Échap` ferme. Mobile : glisser à droite pour lu, à gauche pour plus tard, boutons visibles sur chaque ligne.

## Polices candidates

Choisie dans le menu Démo. Toutes sous licence OFL (fichiers `OFL-*.txt` dans `polices/`), variables, avec chiffres tabulaires. Mono : Spline Sans Mono, réservée aux identifiants (CVE, numéros de texte) et aux citations.

1. **Schibsted Grotesk** : née pour la presse en ligne, très nette en petit corps, elle donne un ton d'analyste et tient bien les titres longs en semi-gras. **Défaut du prototype** (choix de l'utilisateur).
2. **Instrument Sans** : compacte et neutre, ses formes resserrées donnent de la densité sans fatigue (axe de largeur inclus).
3. **Atkinson Hyperlegible Next** : conçue pour distinguer chaque caractère, la plus sûre pour un lecteur moins technique ou une lecture fatiguée le soir, au prix d'une allure plus large.

Inter, Geist et les polices système sont écartées par choix (trop vues).

## Choix de couleur

Tout est en OKLCH dans `tokens.css`, avec `light-dark()` : le thème suit le système, le menu Démo le force. Accent ocre (teinte 85) limité au nouveau, à la sélection et aux interrupteurs. « À confirmer » est un orange brûlé (teinte 42), écarté de l'ocre, avec un losange et son libellé. Contrastes texte vérifiés par calcul : 5,4:1 au minimum (clair et sombre), bordures de composants à 3:1 ou plus.

## Mise en page responsive

- **Mobile (moins de 761 px)** : une colonne, détail en plein écran.
- **761 à 1023 px** : une colonne, détail en panneau à droite qui recouvre la liste.
- **1024 à 1279 px** : liste et détail côte à côte (le détail suit la sélection, sans clic), domaines dans la barre du haut de la liste.
- **1280 px et plus** : barre latérale (À trier, Plus tard, domaines avec compteurs, Réglages), liste (28 à 42 rem, 46 rem dès 1700 px) et détail qui prend le reste. Le contenu du détail est plafonné à 50 rem (54 rem dès 1700 px) et centré dans sa colonne, donc pas de marge perdue à 1920 px.
- Sur grand écran, les réglages passent en lignes (nom, quantité, interrupteur) avec un volet de repères à droite.
- Les chiffres tabulaires ne s'appliquent qu'aux nombres (compteurs, âges, dates) : sur Schibsted Grotesk ils élargissent aussi la ponctuation.

## Filtres, recherche, tri, vues

- **Filtres** (bouton « Filtres », touche `f`) : fiabilité, urgence et exposition, criticité, période, statut, sources et origine, à vérifier, couverture. Ils se combinent par ET et s'affichent en puces amovibles, avec le nombre de résultats, « Tout effacer » et « Enregistrer cette vue ». Aucun filtre n'est visible tant qu'aucun n'est actif. Le panneau est intégré (sous la barre de la liste sur PC, volet non bloquant qui monte du bas sur mobile), jamais une modale. Un filtre de statut remplace la séparation À trier / Plus tard, pour relire ce qui est lu ou masqué.
- **Criticité et « te concerne »** : champs réels du worker (`criticite`, `concerne`, `urgent_criticite`, `criticite_raisons`), exportés par `exporter.py`. Repli : si un export plus ancien ne les contient pas, `donnees.js` (`completerExposition`) les simule à partir du texte (CVSS cité, mot « exploit », Microsoft, Fortinet ou Debian) et le signale « Valeur simulée » en info-bulle.
- **Domaine Fuites** (`fuites`, touche `5`) : sources réelles (Have I Been Pwned, DataBreaches.net, ransomware.live, BonjourLaFuite). Une revendication non confirmée (uniquement ransomware.live) affiche « Revendication non confirmée » ; une fuite qui touche l'inventaire affiche « Te concerne » et ses raisons de criticité dans le détail. L'inventaire de dev contient trois entrées ajoutées pour la démonstration (Decathlon, Gîtes de France, Assurance Retraite).
- **Recherche** : champ dans la barre, `/` ou `Ctrl+K`. Panneau ancré en haut, sans fond bloquant ; plein texte dans titres, résumés, extraits d'articles et noms de sources, sans accents ni casse, termes surlignés ; les filtres actifs s'appliquent. Flèches et Entrée pour ouvrir, Échap pour fermer.
- **Tri** : Importance (urgents, puis nouveau par importance) ou Plus récent.
- **Vues** : barre latérale (1280 px et plus) ou bouton « Vues » (en dessous). « Mon matin » et « Géopolitique fiable » par défaut ; enregistrer, renommer, supprimer (avec annulation), dans `localStorage`. « Géopolitique fiable » est vide avec l'export actuel : la règle plafonne la géopolitique à « À confirmer » quand une seule partie s'exprime.
- URL de démonstration : `?f=fiab.verte,urgent,periode.7j,panneau`, `?recherche=mot`, `?tri=recent`.
