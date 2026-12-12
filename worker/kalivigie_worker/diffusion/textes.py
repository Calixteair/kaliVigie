"""Briques de texte communes aux gabarits : libellés, nettoyage, liens, dates en français."""

from __future__ import annotations

import unicodedata
from datetime import date

from .selection import SujetRetenu

FIABILITE = {  # (forme, libellé) : la couleur n'est jamais seule à porter le sens
    "verte": ("●", "Fiable"),
    "orange": ("◆", "À confirmer"),
    "rouge": ("▲", "Fragile"),
    None: ("○", "Non évaluée"),
}
CRITICITE = {"critique": "Critique", "elevee": "Élevée", "moyenne": "Moyenne", "faible": "Faible"}
_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_MOIS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


def une_ligne(texte: str, longueur: int) -> str:
    """Texte du web sur une ligne : sans caractère de contrôle ni de mise en forme, borné."""
    propre = "".join(c if not unicodedata.category(c).startswith("C") else " " for c in texte)
    propre = " ".join(propre.split())
    return propre if len(propre) <= longueur else propre[: longueur - 1].rstrip() + "…"


def date_fr(jour: date) -> str:
    return f"{_JOURS[jour.weekday()]} {jour.day} {_MOIS[jour.month - 1]} {jour.year}"


def pluriel(n: int, singulier: str, pluriel_: str) -> str:
    return f"{n} {singulier if n < 2 else pluriel_}"


def lien_sujet(origine: str, sujet_id: int) -> str:
    return f"{origine}/?s={int(sujet_id)}"


def etiquette(s: SujetRetenu) -> str:
    """« Te concerne » ou la criticité ; vide sinon."""
    if s.concerne:
        return "Te concerne"
    return f"Criticité {CRITICITE[s.criticite].lower()}" if s.criticite in CRITICITE else ""


def fiabilite(s: SujetRetenu) -> tuple[str, str]:
    return FIABILITE.get(s.fiabilite, FIABILITE[None])


def resume_comptes(nb: int, concernes: int) -> str:
    base = pluriel(nb, "nouveau sujet", "nouveaux sujets")
    if not concernes:
        return base
    return f"{base}, {concernes} {'te concerne' if concernes < 2 else 'te concernent'}"
