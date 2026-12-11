"""Briques communes des prompts : nettoyage des textes non fiables et délimiteurs à jeton.

Les modules `juge`, `tri` et `resume` y construisent leurs messages : consigne dans `system`
(où `@@JETON@@` est remplacé par le jeton de l'appel), blocs de données non fiables dans `user`,
chacun entre `<<<NOM-jeton>>>` et `<<<FIN-NOM-jeton>>>`.
"""

from __future__ import annotations

import secrets
import unicodedata
from collections.abc import Sequence

__all__ = [
    "JETON",
    "bloc",
    "bloc_article",
    "construire_messages",
    "ligne",
    "nettoyer",
    "nouveau_jeton",
]

JETON = "@@JETON@@"  # marque du jeton dans les gabarits de consigne
_MARGE = 4  # on tronque avant de nettoyer : le nettoyage ne rallonge jamais le texte

# Chevrons, écrits en échappements (ils ressemblent à < et >) : ASCII, pleine chasse
# (U+FF1C, U+FF1E), guillemets simples et doubles angulaires, crochets et parenthèses angulaires.
_CHEVRONS = dict.fromkeys(
    map(
        ord,
        "\u003c\u003e\uff1c\uff1e\u2039\u203a\u2329\u232a\u27e8\u27e9\u27ea\u27eb"
        "\u276c\u276d\u276e\u276f\u2770\u2771\u3008\u3009\u300a\u300b\ufe64\ufe65"
        "\u226a\u226b\u29fc\u29fd\u2985\u2986",
    ),
    " ",
)


def nettoyer(texte: str, longueur: int) -> str:
    """Texte sur une ligne, sans chevrons, caractères de contrôle ni caractères bidi.

    Il ne peut ni refermer un délimiteur ni cacher du texte par inversion d'affichage. La forme
    est NFC : NFKC changerait le sens des chiffres (`10⁶` deviendrait `106`, `1½` `11⁄2`).
    """
    normal = unicodedata.normalize("NFC", texte[: longueur * _MARGE]).translate(_CHEVRONS)
    # Cc : contrôles ; Cf : bidi (U+202A-202E, U+2066-2069), invisibles ; Zl/Zp : séparateurs.
    visible = "".join(
        " " if unicodedata.category(c) in {"Cc", "Cf", "Zl", "Zp"} else c for c in normal
    )
    return " ".join(visible.split())[:longueur].rstrip()


def ligne(etiquette: str, texte: str, longueur: int) -> str:
    """`Étiquette : texte nettoyé`, une ligne de bloc."""
    return f"{etiquette} : {nettoyer(texte, longueur)}"


def nouveau_jeton(jeton: str | None = None) -> str:
    """Jeton aléatoire propre à l'appel (`jeton` ne sert qu'aux tests)."""
    return jeton or secrets.token_hex(8)


def bloc(nom: str, jeton: str, lignes: Sequence[str]) -> str:
    """Bloc de données non fiables, délimité par un jeton qu'une page ne peut pas deviner."""
    return f"<<<{nom}-{jeton}>>>\n" + "\n".join(lignes) + f"\n<<<FIN-{nom}-{jeton}>>>"


def bloc_article(
    jeton: str, titre: str, debut: str, longueur_titre: int, longueur_debut: int
) -> str:
    """Bloc ARTICLE « Titre / Début » du juge et du tri."""
    return bloc(
        "ARTICLE",
        jeton,
        [ligne("Titre", titre, longueur_titre), ligne("Début", debut, longueur_debut)],
    )


def construire_messages(consigne: str, jeton: str, parties: Sequence[str]) -> list[dict[str, str]]:
    """Messages `system` (consigne, jeton posé) et `user` (parties séparées d'une ligne vide)."""
    return [
        {"role": "system", "content": consigne.replace(JETON, jeton)},
        {"role": "user", "content": "\n\n".join(parties)},
    ]
