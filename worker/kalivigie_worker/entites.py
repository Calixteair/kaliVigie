"""Extraction d'entités (P2) : motifs forts (CVE, CELEX, NOR, motifs de pack) et termes de pack."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field

from .packs import Pack

MAX_PAR_TYPE = 50
MAX_CARACTERES = 20_000
# Une valeur plus longue est ignorée, pas tronquée : un vrai identifiant (CVE, CELEX, produit) tient
# en bien moins, et une troncature fabriquerait une fausse entité commune à plusieurs articles. Le
# plafond tient les valeurs loin de la limite d'une entrée d'index btree (~2,7 ko) de sujet_entites.
MAX_VALEUR = 200

# ASCII seulement : `\d` accepterait des chiffres Unicode (arabes-indiens, etc.), que NVD refuse.
CVE = re.compile(r"CVE-\d{4}-\d{4,7}", re.IGNORECASE | re.ASCII)
CVE_SQL = "^CVE-[0-9]{4}-[0-9]{4,7}$"  # même motif pour Postgres (sensible à la casse)
_MOTIFS_INTEGRES: dict[str, re.Pattern[str]] = {
    "cve": CVE,
    "celex": re.compile(r"\b[1-9]\d{4}[A-Z]{1,2}\d{4}\b"),
    "nor": re.compile(r"\b[A-Z]{4}\d{7}[A-Z]\b"),
}


@dataclass(frozen=True)
class Entites:
    forts: dict[str, tuple[str, ...]] = field(default_factory=dict)
    termes: tuple[str, ...] = ()

    def nb_forts(self) -> int:
        return sum(len(valeurs) for valeurs in self.forts.values())

    def to_json(self) -> str:
        return json.dumps(
            {"forts": {t: list(v) for t, v in self.forts.items()}, "termes": list(self.termes)},
            ensure_ascii=False,
            sort_keys=True,
        )


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, blancs (insécables compris) réduits à une espace : pour comparer
    sans tenir compte de la casse, des accents ni de la mise en forme."""
    decompose = unicodedata.normalize("NFD", texte.casefold())
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sans_accents).strip()


def motif_mot(nom: str, *, casse: bool = False) -> re.Pattern[str] | None:
    """Motif d'un nom en mots entiers. Par défaut à chercher dans un texte passé par `normaliser` ;
    avec `casse`, à chercher dans le texte brut en respectant la casse (blancs tolérés)."""
    if casse:
        mots = nom.split()
        corps = r"\s+".join(re.escape(m) for m in mots)
    else:
        corps = re.escape(normaliser(nom))
    return re.compile(rf"(?<!\w){corps}(?!\w)") if corps else None


@dataclass(frozen=True)
class _Termes:
    motif: re.Pattern[str]
    originaux: dict[str, str]  # forme pliée -> terme tel qu'écrit dans le pack


@dataclass(frozen=True)
class _PackEntites:
    regex: tuple[re.Pattern[str], ...]
    termes: _Termes | None


def _compiler_termes(liste: Iterable[str]) -> _Termes | None:
    originaux: dict[str, str] = {}
    for terme in liste:
        plie = normaliser(terme)
        if plie:
            originaux.setdefault(plie, terme.strip())
    if not originaux:
        return None
    alternatives = "|".join(re.escape(t) for t in sorted(originaux, key=len, reverse=True))
    return _Termes(re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)"), originaux)


def _compiler_pack(pack: Pack) -> _PackEntites:
    regex = tuple(re.compile(m) for m in pack.entites.get("regex") or ())
    return _PackEntites(regex, _compiler_termes(pack.entites.get("liste") or ()))


def _ajouter(forts: dict[str, set[str]], type_: str, valeur: str) -> None:
    valeur = valeur.strip()
    if len(valeur) > MAX_VALEUR:
        return
    if CVE.fullmatch(valeur):  # motif de pack qui ne voit qu'une CVE : pas de doublon avec `cve`
        type_, valeur = "cve", valeur.upper()
    if valeur:
        forts.setdefault(type_, set()).add(valeur)


class Extracteur:
    """Motifs compilés une fois ; `extraire` n'applique que les packs de l'article."""

    def __init__(self, packs: Iterable[Pack]) -> None:
        self._packs = {p.id: _compiler_pack(p) for p in packs}

    def extraire(self, titre: str, texte: str, pack_ids: set[str]) -> Entites:
        brut = f"{titre}\n{texte or ''}"[:MAX_CARACTERES]
        forts: dict[str, set[str]] = {}
        for type_, motif in _MOTIFS_INTEGRES.items():
            for m in motif.finditer(brut):
                _ajouter(forts, type_, m.group(0).upper() if type_ == "cve" else m.group(0))
        termes: set[str] = set()
        for pack_id in sorted(pack_ids & self._packs.keys()):
            entites = self._packs[pack_id]
            for motif in entites.regex:
                for m in motif.finditer(brut):
                    _ajouter(forts, f"motif:{pack_id}", m.group(0))
            termes |= _termes_trouves(entites.termes, brut)
        return Entites(
            forts={t: tuple(sorted(v)[:MAX_PAR_TYPE]) for t, v in sorted(forts.items())},
            termes=tuple(sorted(termes)[:MAX_PAR_TYPE]),
        )


def _termes_trouves(termes: _Termes | None, brut: str) -> set[str]:
    if termes is None:
        return set()
    return {termes.originaux[m.group(0)] for m in termes.motif.finditer(normaliser(brut))}
