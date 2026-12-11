<!-- SEED: re-run /impeccable document once there's code to capture the actual tokens and components. -->
---
name: kaliVigie
description: Veille multi-domaines perso, sujets résumés et sourcés, fiabilité qui s'explique.
---

# Design System: kaliVigie

## 1. Overview

**Creative North Star: "La lampe de la vigie"**

Une seule lumière chaude dans une pièce calme : l'interface est sobre, presque silencieuse, et l'accent ocre ne s'allume que là où il y a quelque chose à voir (le nouveau, la sélection, l'action en cours). Le reste est fait de neutres légèrement réchauffés, d'une typographie dense et nette, et d'informations alignées comme dans un carnet d'analyste. On trie vite, on lit au calme, on fait confiance parce que tout est sourcé et expliqué.

Le système rejette explicitement ce que PRODUCT.md nomme : la **chaîne d'info en continu** (bandeaux rouges, « ALERTE », compteurs, anxiété), le **tableau de bord SaaS générique** (cartes identiques, gros chiffres, dégradés) et le **terminal de hacker néon** (vert sur noir, clichés cyber). Références : la vitesse et la netteté de Linear et Raycast, le confort de lecture de Readwise Reader.

Motion : sobre et réactive. Retours d'état et transitions courtes (sortie exponentielle), aucune chorégraphie d'entrée, tout coupé sous `prefers-reduced-motion`.

**Key Characteristics:**
- Neutres réchauffés et un seul accent ocre, rare.
- Liste dense plutôt que grille de cartes.
- Le nouveau se voit par la lumière (accent), pas par l'alarme.
- Clair le jour, sombre le soir (suit le système), les deux soignés à égalité.
- Clavier d'abord sur PC, geste et tap sur mobile.

## 2. Colors

Palette sobre : neutres teintés vers l'ocre, un accent ocre, et les trois couleurs de fiabilité qui sont les seules couleurs franches de l'écran.

### Primary
- **Ocre de la lampe** ([valeur à fixer à l'implémentation], famille ambre ou ocre en OKLCH) : sélection, focus, marqueur « nouveau depuis ta visite », action principale.

### Neutral
- **Papier chaud** (fond clair) et **Nuit tiède** (fond sombre) : surfaces, jamais `#fff` ni `#000`, chroma faible teinté vers l'ocre. [valeurs à fixer à l'implémentation]
- **Encre** et **encre atténuée** : texte principal et métadonnées (source, date, domaine). [valeurs à fixer à l'implémentation]
- **Filet** : séparateurs de liste, 1px. [valeur à fixer à l'implémentation]

### Fiabilité (rôle sémantique, hors palette de marque)
- **Fiable**, **À confirmer**, **Fragile** : vert, jaune-orangé, rouge, désaturés pour rester calmes. [valeurs à fixer à l'implémentation]

### Named Rules
**The One Lamp Rule.** L'accent ocre couvre au plus 10 % d'un écran. Il signale le nouveau, la sélection et l'action ; rien d'autre. Sa rareté est le message.

**The Not-Orange Rule.** L'ocre de l'accent et la couleur « À confirmer » de la fiabilité ne doivent jamais se confondre : écart de teinte net (vérifié côte à côte, clair et sombre), et la fiabilité porte toujours une forme et un libellé en plus de sa couleur.

**The Calm Red Rule.** Le rouge « Fragile » est une étiquette, jamais un fond, un bandeau ou un clignotement.

## 3. Typography

**Display Font:** [une seule sans-serif à choisir à l'implémentation : neutre, très lisible, dense, avec chiffres tabulaires]
**Body Font:** la même
**Label/Mono Font:** une mono discrète pour les identifiants (CVE, CELEX, NOR) et les extraits cités courts

**Character:** une seule voix nette, sans effet ; la hiérarchie vient de la taille et de la graisse, pas de la variété des familles.

### Hierarchy
- **Title** (titre de sujet) : graisse moyenne à semi-grasse, taille de lecture confortable sur mobile.
- **Body** (résumé) : 65 à 75 caractères par ligne au maximum en lecture.
- **Label** (source, date, domaine, raisons de fiabilité) : petite taille, encre atténuée, jamais en capitales décoratives.
- [échelle exacte à fixer à l'implémentation, rapport d'au moins 1,25 entre niveaux]

### Named Rules
**The One Voice Rule.** Une seule famille sans-serif dans toute l'interface ; la mono est réservée aux identifiants et n'habille jamais un titre.

## 4. Elevation

Plat par défaut : la profondeur vient des tons (surface et fond) et des filets, pas des ombres. Une ombre légère n'apparaît qu'en réponse à un état (élément saisi ou panneau ouvert au-dessus de la liste).

## 5. Components

[À documenter au prochain passage `/impeccable document`, une fois les composants construits : ligne de sujet, pastille de fiabilité, marqueur nouveau, barre de domaines, actions de tri, panneau de sources.]

## 6. Do's and Don'ts

### Do:
- **Do** tinter chaque neutre vers l'ocre (chroma 0,005 à 0,01) ; jamais `#fff` ni `#000`.
- **Do** donner à la fiabilité une forme et un libellé en plus de la couleur (daltonisme, WCAG 2.2 AA).
- **Do** montrer le nouveau par l'accent ocre et la position en tête de liste.
- **Do** préférer une liste dense séparée par des filets à une grille de cartes.
- **Do** soigner le thème clair et le thème sombre à égalité ; ils suivent le réglage du système.

### Don't:
- **Don't** ressembler à une **chaîne d'info en continu** : pas de bandeaux rouges, pas de « ALERTE », pas de compteurs anxiogènes.
- **Don't** ressembler à un **tableau de bord SaaS générique** : pas de cartes identiques en grille, pas de gros chiffres, pas de dégradés.
- **Don't** ressembler à un **terminal de hacker néon** : pas de vert sur noir, pas de clichés cyber.
- **Don't** utiliser de bordure latérale colorée de plus de 1px comme accent, de texte en dégradé, ni de verre dépoli décoratif.
- **Don't** ouvrir une modale pour trier ou lire : tout se fait en ligne ou dans un panneau.
- **Don't** utiliser de tiret cadratin dans les textes de l'interface.
