---
name: kaliVigie
description: Veille multi-domaines perso, sujets résumés et sourcés, fiabilité qui s'explique.
colors:
  papier-chaud: "oklch(0.972 0.009 85)"
  papier-surface: "oklch(0.989 0.006 85)"
  papier-creux: "oklch(0.945 0.011 85)"
  filet-clair: "oklch(0.885 0.012 82)"
  filet-fort-clair: "oklch(0.62 0.014 78)"
  encre-clair: "oklch(0.25 0.012 70)"
  encre-attenuee-clair: "oklch(0.45 0.014 70)"
  nuit-tiede: "oklch(0.185 0.010 70)"
  nuit-surface: "oklch(0.225 0.011 70)"
  nuit-creux: "oklch(0.275 0.012 70)"
  filet-sombre: "oklch(0.325 0.012 70)"
  filet-fort-sombre: "oklch(0.57 0.014 72)"
  encre-sombre: "oklch(0.935 0.008 85)"
  encre-attenuee-sombre: "oklch(0.75 0.012 80)"
  ocre-texte-clair: "oklch(0.49 0.10 85)"
  ocre-texte-sombre: "oklch(0.82 0.125 88)"
  ocre-lampe-clair: "oklch(0.72 0.135 86)"
  ocre-lampe-sombre: "oklch(0.80 0.13 88)"
  ocre-voile-clair: "oklch(0.952 0.032 88)"
  ocre-voile-sombre: "oklch(0.27 0.035 82)"
  ocre-surligne-clair: "oklch(0.90 0.095 92)"
  ocre-surligne-sombre: "oklch(0.42 0.075 85)"
  ocre-filet-clair: "oklch(0.80 0.09 86)"
  ocre-filet-sombre: "oklch(0.50 0.08 84)"
  sur-ocre: "oklch(0.2 0.02 80)"
  fiable-clair: "oklch(0.45 0.09 152)"
  fiable-sombre: "oklch(0.79 0.10 152)"
  a-confirmer-clair: "oklch(0.50 0.13 42)"
  a-confirmer-sombre: "oklch(0.80 0.11 50)"
  fragile-clair: "oklch(0.47 0.135 12)"
  fragile-sombre: "oklch(0.77 0.115 14)"
typography:
  headline:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "1.4375rem"
    fontWeight: 650
    lineHeight: 1.22
    letterSpacing: "-0.014em"
  title:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 620
    lineHeight: 1.32
    letterSpacing: "-0.006em"
  body:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 560
    lineHeight: 1.4
  caption:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 500
    lineHeight: 1.4
  mono:
    fontFamily: "Spline Sans Mono, ui-monospace, monospace"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.55
    letterSpacing: "-0.01em"
rounded:
  xs: "4px"
  sm: "6px"
  md: "10px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  xxl: "32px"
  xxxl: "48px"
components:
  ligne-sujet:
    backgroundColor: "{colors.papier-chaud}"
    textColor: "{colors.encre-clair}"
    typography: "{typography.body}"
    padding: "12px 16px 8px 24px"
  ligne-sujet-selectionnee:
    backgroundColor: "{colors.ocre-voile-clair}"
  pastille-fiabilite:
    textColor: "{colors.fiable-clair}"
    typography: "{typography.label}"
  marqueur-nouveau:
    backgroundColor: "{colors.ocre-lampe-clair}"
    size: "7px"
    rounded: "{rounded.pill}"
  puce-domaine:
    backgroundColor: "{colors.papier-chaud}"
    textColor: "{colors.encre-attenuee-clair}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    height: "36px"
    padding: "0 12px"
  puce-domaine-active:
    backgroundColor: "{colors.encre-clair}"
    textColor: "{colors.papier-chaud}"
  puce-filtre-active:
    backgroundColor: "{colors.ocre-voile-clair}"
    textColor: "{colors.encre-clair}"
    rounded: "{rounded.pill}"
    height: "32px"
  lateral-item:
    textColor: "{colors.encre-attenuee-clair}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    height: "36px"
    padding: "0 12px"
  lateral-item-actif:
    backgroundColor: "{colors.papier-creux}"
    textColor: "{colors.encre-clair}"
  panneau-filtres:
    backgroundColor: "{colors.papier-surface}"
    padding: "16px"
  recherche-rapide:
    backgroundColor: "{colors.papier-surface}"
    rounded: "{rounded.md}"
    width: "640px"
  detail:
    backgroundColor: "{colors.papier-surface}"
    width: "544px"
  bloc-fiabilite:
    backgroundColor: "{colors.papier-creux}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
  bloc-avertissement:
    textColor: "{colors.encre-clair}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
  citation:
    backgroundColor: "{colors.papier-creux}"
    typography: "{typography.mono}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
  tri-segmente:
    backgroundColor: "{colors.papier-creux}"
    rounded: "{rounded.sm}"
    padding: "2px"
  tri-segmente-actif:
    backgroundColor: "{colors.papier-surface}"
    textColor: "{colors.encre-clair}"
  interrupteur:
    backgroundColor: "{colors.papier-creux}"
    rounded: "{rounded.pill}"
    width: "44px"
    height: "26px"
  interrupteur-actif:
    backgroundColor: "{colors.ocre-lampe-clair}"
  bouton-principal:
    backgroundColor: "{colors.encre-clair}"
    textColor: "{colors.papier-chaud}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    height: "44px"
  menu-vues:
    backgroundColor: "{colors.papier-surface}"
    rounded: "{rounded.md}"
    width: "288px"
    padding: "8px"
---

# Design System: kaliVigie

## 1. Overview

**Creative North Star: "La lampe de la vigie"**

Une seule lumière chaude dans une pièce calme : l'interface est sobre, presque silencieuse, et l'accent ocre ne s'allume que là où il y a quelque chose à voir (le nouveau, la sélection, l'action en cours). Le reste est fait de neutres légèrement réchauffés, d'une typographie dense et nette, et d'informations alignées comme dans un carnet d'analyste. On trie vite, on lit au calme, on fait confiance parce que tout est sourcé et expliqué.

Le système rejette explicitement ce que PRODUCT.md nomme : la **chaîne d'info en continu** (bandeaux rouges, « ALERTE », compteurs, anxiété), le **tableau de bord SaaS générique** (cartes identiques, gros chiffres, dégradés) et le **terminal de hacker néon** (vert sur noir, clichés cyber). Références : la vitesse et la netteté de Linear et Raycast, le confort de lecture de Readwise Reader.

Composition : trois zones qui s'ajoutent avec la largeur. Mobile (moins de 761 px) : une colonne, détail en plein écran. De 761 à 1023 px : une colonne, détail en panneau à droite qui recouvre la liste. À partir de 1024 px : liste (24 à 40 rem) et détail côte à côte, le détail suit la sélection. À partir de 1280 px : barre latérale (15 rem, 16 rem dès 1700 px), liste (28 à 42 rem, 46 rem dès 1700 px) et détail qui prend le reste, son contenu plafonné à 50 rem (54 rem dès 1700 px) et centré. Base d'espacement de 4 px, barre du haut de 52 px.

Motion : sobre et réactive. Retours d'état de 120 à 150 ms, panneaux de 220 ms, tous en sortie exponentielle (`cubic-bezier(0.25, 1, 0.5, 1)`) ; la sortie d'une ligne triée utilise l'entrée accélérée (`cubic-bezier(0.7, 0, 0.84, 0)`, 160 ms). Aucune chorégraphie d'entrée, tout coupé sous `prefers-reduced-motion`.

**Key Characteristics:**
- Neutres réchauffés et un seul accent ocre, rare.
- Liste dense plutôt que grille de cartes.
- Le nouveau se voit par la lumière (accent), pas par l'alarme.
- Clair le jour, sombre le soir (suit le système, forçable), les deux soignés à égalité.
- Clavier d'abord sur PC, geste et tap sur mobile.
- Aucune modale : tout se passe en ligne ou dans un panneau.

## 2. Colors

Palette sobre : neutres teintés vers l'ocre (teinte 70 à 85, chroma 0,006 à 0,014), un accent ocre, et les trois couleurs de fiabilité, seules couleurs franches de l'écran. Tout est en OKLCH et se résout par `light-dark()` : chaque rôle a une valeur claire et une valeur sombre dans le frontmatter (suffixes `-clair` et `-sombre`).

### Primary
- **Ocre de la lampe** (`ocre-lampe`) : remplissages d'accent (point « nouveau », onglet actif, interrupteur allumé, `accent-color` des cases). Ne porte jamais de texte seul.
- **Ocre de lecture** (`ocre-texte`) : texte d'accent (« nouveau : … » dans la ligne et la chronologie, focus, liens d'action), calibré pour le contraste sur le fond.
- **Voile d'ocre** (`ocre-voile`) : fond de la ligne sélectionnée, de la puce de filtre active, du résultat de recherche retenu.
- **Surligneur** (`ocre-surligne`) : fond de `mark` pour les termes cherchés. **Filet d'ocre** (`ocre-filet`) : bordure des puces actives.
- **Sur ocre** (`sur-ocre`) : encre foncée posée sur un remplissage ocre (curseur de l'interrupteur allumé).

### Neutral
- **Papier chaud** (`papier-chaud`) et **Nuit tiède** (`nuit-tiede`) : fond de page. Jamais `#fff` ni `#000`.
- **Papier de surface** et **Nuit de surface** : barre, détail, panneaux, menus ; légèrement au-dessus du fond.
- **Papier creux** et **Nuit creuse** : zones en creux (blocs de fiabilité, citations, contrôles segmentés, survol).
- **Encre** et **encre atténuée** : texte principal, puis métadonnées (source, date, domaine, raisons). Contraste texte vérifié à 5,4:1 minimum dans les deux thèmes.
- **Filet** : séparateurs de liste, 1 px. **Filet fort** : bordure de composant interactif, 3:1 minimum.

### Fiabilité (rôle sémantique, hors palette de marque)
- **Fiable** (teinte 152), **À confirmer** (teinte 42, orange brûlé), **Fragile** (teinte 12) : désaturés pour rester calmes. « Non évaluée » n'a pas de couleur propre : elle prend l'encre atténuée, en pointillé.

### Named Rules
**The One Lamp Rule.** L'accent ocre couvre au plus 10 % d'un écran. Il signale le nouveau, la sélection et l'action ; rien d'autre. Sa rareté est le message.

**The Not-Orange Rule.** L'ocre de l'accent (teinte 85 à 88) et la couleur « À confirmer » de la fiabilité (teinte 42) ne doivent jamais se confondre : écart de teinte net (vérifié côte à côte, clair et sombre), et la fiabilité porte toujours une forme et un libellé en plus de sa couleur.

**The Calm Red Rule.** Le rouge « Fragile » est une étiquette, jamais un fond, un bandeau ou un clignotement.

**The Shape Before Color Rule.** La fiabilité n'est jamais portée par la seule couleur : rond plein et coche (fiable), losange et tiret (à confirmer), triangle et point d'exclamation (fragile), rond pointillé et point d'interrogation (non évaluée), toujours suivis du libellé. Test : en niveaux de gris, on doit encore lire le verdict.

## 3. Typography

**Display Font:** Schibsted Grotesk (avec `system-ui, sans-serif`), variable 400 à 900, auto-hébergée
**Body Font:** la même
**Label/Mono Font:** Spline Sans Mono (avec `ui-monospace, monospace`), variable 300 à 700

**Character:** née pour la presse en ligne, très nette en petit corps : une seule voix d'analyste, sans effet. La hiérarchie vient de la taille et de la graisse, pas de la variété des familles. Instrument Sans et Atkinson Hyperlegible Next restent disponibles comme réglage de lecture (confort, lecteur fatigué), jamais comme défaut.

### Hierarchy
- **Headline** (650, 1,4375 rem puis 1,5 rem sous 761 px, 1,22) : titre du détail, titres d'état et de réglages ; interlettrage -0,014 em.
- **Title** (620, 1,0625 rem puis 1,125 rem sous 761 px, 1,32) : titre de sujet dans la ligne ; `text-wrap: balance`. Passe à 520 et encre atténuée quand le sujet est déjà vu.
- **Body** (400, 0,9375 rem puis 1 rem sous 761 px, 1,5) : résumé, 68 caractères au maximum par ligne (`max-width: 68ch`), `text-wrap: pretty`. En thème sombre : graisse 420, interligne 1,56, chasse +0,008 em.
- **Label** (560 à 650, 0,8125 rem) : source, date, domaine, raisons de fiabilité, titres de groupe, légendes de formulaire. Jamais en capitales décoratives.
- **Caption** (500, 0,75 rem) : touches du clavier (`/`, `j`), pied de la recherche, mentions « valeur simulée ».
- **Mono** (400 à 500, 0,8125 rem ou 0,88 em en ligne) : identifiants (CVE, CELEX, NOR) et citations courtes uniquement.

Les chiffres tabulaires (`font-variant-numeric: tabular-nums`) ne s'appliquent qu'aux nombres qui s'alignent (compteurs, âges, dates, positions) : sur Schibsted Grotesk ils élargissent aussi la ponctuation.

### Named Rules
**The One Voice Rule.** Une seule famille sans-serif dans toute l'interface ; la mono est réservée aux identifiants et aux citations et n'habille jamais un titre.

**The Fixed Scale Rule.** Échelle fixe en rem, sans `clamp()` : c'est une interface de produit. Seules trois tailles remontent d'un cran sous 761 px (corps, titre, headline).

## 4. Elevation

Plat par défaut : la profondeur vient des tons (fond, surface, creux) et des filets de 1 px, jamais d'une ombre au repos. Une ombre n'apparaît que pour un élément posé au-dessus de la liste, et toujours teintée de l'encre chaude, diffuse et décalée vers l'extérieur.

### Shadow Vocabulary
- **Panneau de détail** (`box-shadow: -12px 0 32px -20px oklch(0.2 0.02 70 / 0.35)`) : seulement de 761 à 1023 px, quand il recouvre la liste. À partir de 1024 px il est dans la grille, sans ombre, séparé par un filet.
- **Recherche rapide** (`0 16px 40px -20px oklch(0.2 0.02 70 / 0.55)`), **menus** (`0 12px 32px -16px oklch(0.2 0.02 70 / 0.5)`), **toast d'annulation** (`0 8px 24px -12px oklch(0.2 0.02 70 / 0.5)`) : éléments flottants.
- **Panneau de filtres mobile** (`0 -12px 32px -18px oklch(0.2 0.02 70 / 0.5)`) : feuille ancrée en bas, 68 % de la hauteur au plus.
- **Focus** (`0 0 0 2px var(--bg), 0 0 0 4px var(--accent)`) : anneau de l'ocre de lecture, décalé du fond. Sur une ligne de sujet : anneau intérieur de 2 px.

### Named Rules
**The Flat-By-Default Rule.** Rien n'a d'ombre au repos. Si une surface projette une ombre sans être au-dessus de la liste, l'ombre est de trop.

## 5. Components

Chaque composant est une liste dense, des filets et des teintes, pas des cartes. Cibles tactiles de 44 px au moins (zones agrandies par pseudo-élément quand l'icône est plus petite). Survol seulement quand `(hover: hover)`.

### Ligne de sujet
- **Forme :** rangée pleine largeur séparée par un filet de 1 px, sans rayon ni carte. Padding 12 px 16 px 8 px 24 px, la marge gauche accueillant le marqueur.
- **Contenu, de haut en bas :** méta (pastille de fiabilité, « Urgent » avec drapeau, « Te concerne », domaines, âge aligné à droite), titre, résumé sur 2 lignes (1 ligne et encre atténuée pour la forme compacte à source unique), ligne « nouveau : … » en ocre de lecture, avertissement de relecture, pied avec sources et actions de tri.
- **États :** survol sur fond de surface ; sélectionnée sur voile d'ocre ; déjà vue : titre en 520 et résumé en encre atténuée. Sur PC les actions de tri n'apparaissent qu'au survol, à la sélection ou au focus ; sur mobile elles restent visibles, et le glissement révèle un fond (voile d'ocre à droite pour « lu », creux à gauche pour « plus tard »).
- **Sortie :** la ligne s'envole en 160 ms (entrée accélérée), un toast propose « annuler » quelques secondes.

### Pastille de fiabilité
- **Forme + libellé + couleur, dans cet ordre de priorité** : icône SVG de 15 px, libellé en 650, 0,8125 rem. Fiable : rond plein et coche ; à confirmer : losange et tiret ; fragile : triangle et point d'exclamation ; non évaluée : rond pointillé et point d'interrogation en 560. Le glyphe est découpé dans la couleur du fond de page.
- Le détail la répète dans un bloc de fiabilité (fond creux, rayon 10 px) avec la phrase de raison et une glose en encre atténuée.

### Marqueur « nouveau »
- Point de 7 px en ocre de la lampe, à gauche de la ligne, avec l'infobulle « Nouveau depuis ta dernière visite ». Doublé de la ligne « nouveau : … » en ocre de lecture. Seul usage de l'accent sur la liste au repos.

### Barre latérale et domaines
- **Barre latérale (1280 px et plus) :** 15 rem, fond de page, filet à droite. Groupes : À trier, Plus tard, domaines avec compteurs tabulaires, vues enregistrées, Réglages en bas. Item : 36 px de haut, rayon 6 px, encre atténuée ; actif en creux avec encre pleine.
- **En dessous de 1280 px :** onglets (À trier, Plus tard) soulignés de 2 px en ocre de la lampe, et rangée de **puces de domaine** (pilule de 36 px, filet de 1 px, encre atténuée) défilante sur mobile, repliée sur plusieurs lignes de 761 à 1279 px. Puce active : fond d'encre, texte de la couleur du fond. Touche de raccourci (`1` à `4`) masquée au tactile.

### Puces de filtre et panneau de filtres
- **Filtres invisibles tant qu'inactifs :** au repos, seul un bouton « Filtres » (36 px, filet fort) existe, avec un badge de compte quand des filtres sont posés. Chaque filtre actif devient une **puce active** (voile d'ocre, filet d'ocre, pilule de 32 px, croix de retrait) suivie d'un bilan et d'un lien « effacer ».
- **Panneau de filtres :** intégré sous la barre, jamais modal. Groupes de choix en pilules (`aria-pressed`, actif : creux et bord d'encre) dans une grille adaptative (`minmax(15rem, 1fr)`), listes repliables, pied collant avec compte de résultats. Sur mobile, feuille ancrée en bas, la liste reste visible et défilable derrière.

### Recherche rapide
- Champ en lecture dans la barre (« Rechercher », touche `/`), icône seule sous 761 px. Ouverture : palette ancrée en haut au centre (40 rem, rayon 10 px, ombre de flottant), **sans fond bloquant** (`aria-modal="false"`). Champ de 52 px avec soulignement d'ocre au focus, résultat retenu sur voile d'ocre, termes trouvés surlignés (`mark`), pied rappelant les touches.

### Panneau de détail
- **Placement :** colonne de droite dès 1024 px, panneau de 34 rem de 761 à 1023 px, plein écran sous 761 px (entrée par la droite en 220 ms). Barre collante (précédent, suivant, position `3 / 40`, fermer), corps en grille d'espacement de 24 px, pied collant avec les actions de tri.
- **Phrase et citation :** chaque phrase du résumé est un bouton (numéro, texte, chevron qui tourne de 90°) qui déplie sa **citation** : bloc creux de rayon 10 px, texte en mono 0,8125 rem, source et origine en dessous.
- **Bloc d'avertissement :** bordure de 1 px en filet fort, rayon 10 px, icône d'information en encre atténuée et titre en 650 (relecture, fidélité non contrôlée, phrases retirées). Jamais de fond coloré ni de rouge : l'avertissement informe, il n'alarme pas.
- **Bloc d'exposition (criticité et « Te concerne ») :** bloc creux de la même famille que la fiabilité, titre en 650 puis raisons en liste ; « Te concerne » est une étiquette en encre pleine 650, sans couleur. Une valeur simulée est signalée par une mention en pointillé.
- **Chronologie du nouveau :** date en colonne de 5,5 rem, ce qui a changé en ocre de lecture ; l'ancien repasse en encre normale. Sources : titre, origine en clair, extrait.

### Actions de tri
- **Boutons d'icône :** 36 px, rayon 6 px, encre atténuée, creux au survol (lu : coche, plus tard : horloge, pas intéressé : tiret dans un rond).
- **Contrôle segmenté de tri** (par ordre d'importance ou récent) : fond creux, rayon 6 px, padding 2 px ; segment actif sur surface avec filet fort de 1 px en `box-shadow`.
- **Boutons du pied de détail :** 44 px, filet fort, rayon 6 px ; le principal est plein d'encre. Touche de raccourci affichée à droite sur grand écran seulement.

### Interrupteurs des réglages
- Piste de 44 × 26 px, pilule, creux et filet fort ; allumé : ocre de la lampe avec filet d'ocre de lecture, curseur de 17 px en encre foncée qui glisse en 150 ms. Zone tactile élargie de 4 px de chaque côté (`role="switch"`, `aria-checked`).
- Niveau Tout / Important / Majeur : contrôle segmenté de 40 px, expliqué en une phrase dessous ; grisé à 45 % quand le domaine est éteint. À partir de 1024 px, la ligne de réglage devient nom, niveau, interrupteur sur une rangée.

### Menu des vues
- Popover natif de 18 rem (rayon 10 px, filet fort, ombre de flottant) ancré au bouton « Vues ». Une vue enregistrée est un item de la barre latérale avec renommer et supprimer (visibles au survol, toujours dans le menu), et un item « Nouvelle vue » en encre atténuée. Édition en ligne du nom, bordure d'ocre de lecture.

## 6. Do's and Don'ts

### Do:
- **Do** tinter chaque neutre vers l'ocre (chroma 0,005 à 0,014) ; jamais `#fff` ni `#000`.
- **Do** donner à la fiabilité une forme et un libellé en plus de la couleur (daltonisme, WCAG 2.2 AA).
- **Do** montrer le nouveau par l'accent ocre (point et ligne « nouveau : … ») et la position en tête de liste.
- **Do** préférer une liste dense séparée par des filets à une grille de cartes.
- **Do** soigner le thème clair et le thème sombre à égalité ; ils suivent le réglage du système.
- **Do** garder les filtres invisibles tant qu'ils sont inactifs : un bouton, puis des puces actives seulement quand il y en a.
- **Do** composer en trois zones (barre latérale, liste, détail) dès 1280 px, et replier proprement en dessous.
- **Do** garder les bordures de composant à 3:1 (filet fort) et les cibles tactiles à 44 px.
- **Do** couper tout mouvement sous `prefers-reduced-motion`.

### Don't:
- **Don't** ressembler à une **chaîne d'info en continu** : pas de bandeaux rouges, pas de « ALERTE », pas de compteurs anxiogènes.
- **Don't** ressembler à un **tableau de bord SaaS générique** : pas de cartes identiques en grille, pas de gros chiffres, pas de dégradés.
- **Don't** ressembler à un **terminal de hacker néon** : pas de vert sur noir, pas de clichés cyber.
- **Don't** utiliser de bordure latérale colorée de plus de 1px comme accent, de texte en dégradé, ni de verre dépoli décoratif.
- **Don't** ouvrir une modale pour trier, filtrer, chercher ou lire : tout se fait en ligne ou dans un panneau, sans fond bloquant.
- **Don't** porter la fiabilité par la couleur seule, ni utiliser le rouge « Fragile » en fond, bandeau ou clignotement.
- **Don't** utiliser l'ocre pour autre chose que le nouveau, la sélection et l'action, ni le laisser dépasser 10 % de l'écran.
- **Don't** mélanger une deuxième famille sans-serif, ni mettre un titre en mono.
- **Don't** poser une ombre au repos.
- **Don't** utiliser de tiret cadratin dans les textes de l'interface.
