"""Vérificateur de citations : la citation d'une phrase figure-t-elle dans l'article ?

Règle : une citation est `ok` seulement si la suite de ses mots (`\\w+`, casse, guillemets,
apostrophes et tirets unifiés) est identique à une suite contiguë de mots du texte. Seules la
ponctuation et les espaces sont tolérés : un chiffre, un nom, une négation ou un mot qui change
rend la citation fautive. La recherche s'ancre sur le mot le plus rare de la citation, sans
fenêtre glissante. Le score de similarité (difflib) n'est qu'un diagnostic, calculé quand la
citation est refusée : il ne décide jamais.

Une citation trop générique (courte, peu de mots longs) ou déjà employée dans le même résumé est
refusée aussi. `ok` veut dire « la citation est dans l'article », pas « la phrase est fidèle à sa
citation » ; c'est le rôle du contrôle des éléments clés ci-dessous, puis du juge de fidélité
(`fidelite.py`).

Contrôle des éléments clés (couche 1, gratuit) : tout nombre, année et identifiant (CVE, CELEX, NOR,
version) de la phrase doit aussi figurer dans sa citation, sinon la phrase dit plus que ce qu'elle
cite (`elements_cles`, `elements_manquants`). Ce sont les seuls éléments qui ne se traduisent pas.
Les noms propres, eux, se traduisent (Première dame / First Lady) : leur absence n'est qu'un indice
pour le juge de fidélité (`noms_propres`, `noms_absents`).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cached_property
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .resume import Resume

__all__ = [
    "LONGUEUR_MAX",
    "LONGUEUR_MIN",
    "MOTS_LONGS_MIN",
    "MOTS_MIN",
    "Verification",
    "elements_cles",
    "elements_manquants",
    "noms_absents",
    "noms_propres",
    "normaliser",
    "verifier",
    "verifier_phrases",
    "verifier_resume",
]

LONGUEUR_MIN = 40  # caractères de la citation normalisée
LONGUEUR_MAX = 400
MOTS_MIN = 6
MOTS_LONGS_MIN = 3  # mots d'au moins `LONGUEUR_MOT_LONG` lettres
LONGUEUR_MOT_LONG = 5
# Diagnostic de similarité (ne décide jamais) : fenêtres bornées autour des mots rares.
MAX_ANCRES = 3
MAX_OCCURRENCES = 10
MAX_COMPARAISONS = 30
MOT_MIN = 4

_TRADUCTION = {
    **dict.fromkeys(map(ord, "‘’‚‛′ʼ`´"), "'"),
    **dict.fromkeys(map(ord, "“”„‟″«»"), '"'),
    **dict.fromkeys(map(ord, "‐‑‒–—―−"), "-"),
}
_MOT = re.compile(r"\w+")


@dataclass(frozen=True)
class Verification:
    ok: bool
    score: float  # 1,0 si ok ; sinon similarité de la meilleure fenêtre (diagnostic seulement)
    position: int | None  # début du passage dans le texte (NFC), None si introuvable
    passage: str | None  # extrait réel de l'article, texte d'origine ; None si introuvable


_ECHEC = Verification(False, 0.0, None, None)


def normaliser(texte: str) -> str:
    """Forme de comparaison floue : NFC, minuscules, ponctuation unifiée, espaces compressés.

    NFC et non NFKC : NFKC change les chiffres (`10⁶` deviendrait `106`).
    """
    unifie = unicodedata.normalize("NFC", texte).lower().translate(_TRADUCTION)
    return " ".join(unifie.split())


def _mots(texte: str) -> list[str]:
    plat = unicodedata.normalize("NFC", texte).translate(_TRADUCTION)
    return [m.group().lower() for m in _MOT.finditer(plat)]


class _Texte:
    """Texte d'un article indexé par mot : le calcul est fait une fois pour toutes ses citations."""

    def __init__(self, texte: str) -> None:
        self.brut = unicodedata.normalize("NFC", texte)
        plat = self.brut.translate(_TRADUCTION)  # mêmes positions que `brut`
        trouves = list(_MOT.finditer(plat))
        self.mots = [m.group().lower() for m in trouves]
        self.bornes = [m.span() for m in trouves]
        self.index: dict[str, list[int]] = {}
        for i, mot in enumerate(self.mots):
            self.index.setdefault(mot, []).append(i)

    @cached_property
    def normalise(self) -> str:
        return normaliser(self.brut)

    def chercher(self, mots: list[str]) -> int | None:
        """Rang du premier mot d'une suite contiguë identique à `mots`, ou None."""
        ancre = min(range(len(mots)), key=lambda k: len(self.index.get(mots[k], ())))
        for rang in self.index.get(mots[ancre], ()):
            debut = rang - ancre
            if debut >= 0 and self.mots[debut : debut + len(mots)] == mots:
                return debut
        return None


def _generique(citation: str, mots: list[str]) -> bool:
    longs = sum(len(m) >= LONGUEUR_MOT_LONG for m in mots)
    return not (
        LONGUEUR_MIN <= len(citation) <= LONGUEUR_MAX
        and len(mots) >= MOTS_MIN
        and longs >= MOTS_LONGS_MIN
    )


def _ancres(citation: str, texte: str) -> list[tuple[str, int]]:
    """Mots les plus rares de la citation présents dans le texte, avec leur rang d'apparition."""
    mots = {m for m in _MOT.findall(citation) if len(m) >= MOT_MIN}
    comptes = [(texte.count(m), m) for m in sorted(mots, key=len, reverse=True)[:40]]
    presents = sorted((c, m) for c, m in comptes if c > 0)
    return [(m, citation.find(m)) for _, m in presents[:MAX_ANCRES]]


def _departs(citation: str, texte: str) -> list[int]:
    departs: dict[int, None] = {}
    for mot, decalage in _ancres(citation, texte):
        debut = texte.find(mot)
        for _ in range(MAX_OCCURRENCES):
            if debut < 0:
                break
            departs[max(0, debut - decalage)] = None
            debut = texte.find(mot, debut + 1)
    return list(departs)[:MAX_COMPARAISONS]


def _score_flou(citation: str, texte: str) -> float:
    """Meilleur ratio de similarité sur des fenêtres de même longueur (diagnostic)."""
    meilleur = 0.0
    for debut in _departs(citation, texte):
        sm = SequenceMatcher(None, citation, texte[debut : debut + len(citation)], autojunk=False)
        if sm.real_quick_ratio() < meilleur or sm.quick_ratio() <= meilleur:
            continue
        meilleur = max(meilleur, sm.ratio())
    return meilleur


def _verifier_indexe(citation: str, texte: _Texte) -> Verification:
    norme = normaliser(citation)
    mots = _mots(citation)
    if _generique(norme, mots):
        return _ECHEC
    rang = texte.chercher(mots)
    if rang is None:
        return Verification(False, _score_flou(norme, texte.normalise), None, None)
    debut, fin = texte.bornes[rang][0], texte.bornes[rang + len(mots) - 1][1]
    return Verification(True, 1.0, debut, texte.brut[debut:fin])


def verifier(citation: str, texte_article: str) -> Verification:
    """`ok` si la suite de mots de la citation figure à l'identique dans l'article."""
    return _verifier_indexe(citation, _Texte(texte_article))


def _score(verification: Verification) -> float:
    return verification.score


def verifier_phrases(
    resume: Resume, textes_par_id: Mapping[int, str | Sequence[str]]
) -> list[Verification]:
    """Une vérification par phrase du résumé.

    `textes_par_id` : textes vus par le modèle pour chaque article, un seul ou plusieurs (titre et
    extrait) ; la citation doit tenir entièrement dans l'un d'eux. Une citation déjà employée par
    une phrase précédente du résumé est fautive.
    """
    indexes: dict[int, list[_Texte]] = {}
    vues: set[tuple[str, ...]] = set()
    resultats = []
    for phrase in resume.phrases:
        brut = textes_par_id.get(phrase.article_id)
        if brut is None:
            resultats.append(_ECHEC)
            continue
        textes = indexes.setdefault(
            phrase.article_id, [_Texte(t) for t in ([brut] if isinstance(brut, str) else brut)]
        )
        cle = tuple(_mots(phrase.citation))
        if cle in vues:
            resultats.append(_ECHEC)
        else:
            essais = [_verifier_indexe(phrase.citation, t) for t in textes]
            resultats.append(
                next((v for v in essais if v.ok), max(essais, key=_score, default=_ECHEC))
            )
        vues.add(cle)
    return resultats


def verifier_resume(resume: Resume, textes_par_id: Mapping[int, str | Sequence[str]]) -> list[int]:
    """Indices des phrases du résumé dont la citation n'est pas retrouvée dans leur article."""
    return [i for i, v in enumerate(verifier_phrases(resume, textes_par_id)) if not v.ok]


# --- Contrôle des éléments clés : la citation contient-elle ce que la phrase avance ? ---

NOM_LONGUEUR_MIN = 3  # caractères d'un nom propre retenu
PREFIXE_NOM = 5  # lettres communes qui suffisent à rapprocher deux noms (variantes simples)

_IDENTIFIANTS = (
    re.compile(r"(?<!\w)CVE-\d{4}-\d{4,}(?!\w)", re.IGNORECASE),
    re.compile(r"(?<!\w)\d{5}[A-Z]{1,2}\d{4}(?!\w)"),  # CELEX : 32016R0679
    re.compile(r"(?<!\w)[A-Z]{4}\d{7}[A-Z](?!\w)"),  # NOR : INTX2301234A
    re.compile(r"(?<!\w)v?\d+(?:\.\d+){2,}(?!\w)|(?<!\w)v\d+\.\d+(?!\w)", re.IGNORECASE),  # version
)
# Date numérique (24.12.2026, 2026-12-24) : seule l'année compte, le format du jour varie.
# Dans une citation, jour et mois comptent aussi : « 2026-12-07 » appuie « le 7 décembre 2026 ».
_DATE_JMA = re.compile(r"(?<!\w)(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\w)")
_DATE_AMJ = re.compile(r"(?<!\w)(\d{4})-(\d{2})-(\d{2})(?!\w)")
_SEPARATEURS = " \u00a0\u202f.,"
_NOMBRE = re.compile(
    rf"(?<!\w)(?:\d{{1,3}}(?:[{_SEPARATEURS}]\d{{3}})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?!\w)"
)
_MILLIERS = re.compile(rf"(\d{{1,3}}(?:[{_SEPARATEURS}]\d{{3}})+)(?:[.,](\d+))?")
_MOT_NOM = re.compile(r"[^\W\d_][^\W_]*")
_DEBUT_PHRASE = ".!?…"
_OUVRANTS = " \t\"'«“‘([-—–*"

# Mots capitalisés qui ne sont pas des noms propres : début de proposition, mois et jours (ils
# diffèrent entre français et anglais). Comparés sans accents ni casse.
_COMMUNS = frozenset(
    """
    janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre
    january february march april may june july august october december
    lundi mardi mercredi jeudi vendredi samedi dimanche
    monday tuesday wednesday thursday friday saturday sunday
    le la les un une des du aux selon dans pour avec sans sur sous par comme mais donc car
    il elle ils elles nous vous ils ceci cela ces cet cette son sa ses leur leurs notamment ainsi
    enfin puis alors cependant toutefois egalement aussi depuis lors apres avant lorsque quand
    pendant entre chez vers contre parmi selon dont ici voici voila tout tous toute toutes
    the this that these those its his her their our and but for with without from into onto over
    under about after before while when where which who what according also then however
    """.split()  # noqa: SIM905
)


def _plier(texte: str) -> str:
    """Casse et accents ôtés : forme de comparaison des noms."""
    decompose = unicodedata.normalize("NFD", texte.casefold())
    return unicodedata.normalize(
        "NFC", "".join(c for c in decompose if not unicodedata.combining(c))
    )


def _nombre(brut: str) -> str:
    """Valeur normalisée : `1,200`, `1 200`, `1.200`, `1200` donnent `1200` ; `3,5` donne `3.5`."""
    milliers = _MILLIERS.fullmatch(brut)
    if milliers and not milliers.group(1).startswith("0"):
        entier = re.sub(rf"[{_SEPARATEURS}]", "", milliers.group(1))
        decimales = milliers.group(2) or ""
    else:
        entier, _, decimales = brut.replace(",", ".").partition(".")
    entier = entier.lstrip("0") or "0"
    decimales = decimales.rstrip("0")
    return f"{entier}.{decimales}" if decimales else entier


def _identifiant(brut: str) -> str:
    texte = brut.lower()
    return texte[1:] if re.match(r"v\d", texte) else texte


def _debut_de_phrase(texte: str, position: int) -> bool:
    avant = texte[:position].rstrip(_OUVRANTS)
    return not avant or avant[-1] in _DEBUT_PHRASE


@dataclass(frozen=True)
class _Elements:
    nombres: frozenset[str]
    identifiants: frozenset[str]
    mots: tuple[tuple[str, bool], ...]  # (mot sans accents ni casse, nom propre ?) dans l'ordre

    @property
    def noms(self) -> frozenset[str]:
        return frozenset(m for m, nom in self.mots if nom)


def _dates(plat: str, citation: bool) -> list[str]:
    """Années des dates numériques ; pour une citation, leur jour et leur mois aussi."""
    valeurs: list[str] = []
    for m in _DATE_JMA.finditer(plat):
        jour, mois, annee = m.groups()
        valeurs += [annee, _nombre(jour), _nombre(mois)] if citation else [annee]
    for m in _DATE_AMJ.finditer(plat):
        annee, mois, jour = m.groups()
        valeurs += [annee, _nombre(jour), _nombre(mois)] if citation else [annee]
    return valeurs


def _extraire(texte: str, citation: bool = False) -> _Elements:
    plat = unicodedata.normalize("NFC", texte).translate(_TRADUCTION)
    annees = _dates(plat, citation)
    plat = _DATE_AMJ.sub(" ", _DATE_JMA.sub(" ", plat))
    identifiants: set[str] = set()
    for motif in _IDENTIFIANTS:
        identifiants.update(_identifiant(m.group()) for m in motif.finditer(plat))
        plat = motif.sub(" ", plat)
    nombres = {_nombre(m.group()) for m in _NOMBRE.finditer(plat)} | set(annees)
    plat = _NOMBRE.sub(" ", plat)
    mots = tuple(
        (
            _plier(m.group()),
            len(m.group()) >= NOM_LONGUEUR_MIN
            and m.group()[0].isupper()
            and not _debut_de_phrase(plat, m.start())
            and _plier(m.group()) not in _COMMUNS,
        )
        for m in _MOT_NOM.finditer(plat)
    )
    return _Elements(frozenset(nombres), frozenset(identifiants), mots)


def elements_cles(phrase: str) -> set[str]:
    """Éléments qu'une citation doit contenir pour soutenir la phrase : ils ne se traduisent pas.

    - nombres, pourcentages et années, normalisés (`1,200`, `1 200`, `1.200` : `1200` ; `3,5` :
      `3.5`) ; d'une date numérique (`24.12.2026`) on ne garde que l'année ;
    - identifiants : CVE, CELEX, NOR, numéros de version (en minuscules).
    """
    elements = _extraire(phrase)
    return set(elements.nombres | elements.identifiants)


def noms_propres(phrase: str) -> set[str]:
    """Noms propres de la phrase : mots capitalisés d'au moins 3 lettres, sans accents ni casse.

    Hors début de phrase et hors mots courants (mois, jours, « Le », « The »...). Un nom propre
    peut être traduit dans la citation : à n'employer que comme indice.
    """
    return set(_extraire(phrase).noms)


def _nom_present(nom: str, mots: frozenset[str], prefixes: frozenset[str]) -> bool:
    """Le nom figure tel quel dans la citation, ou par un préfixe commun de 5 lettres."""
    return nom in mots or (len(nom) >= PREFIXE_NOM and nom[:PREFIXE_NOM] in prefixes)


def elements_manquants(phrase: str, citation: str) -> set[str]:
    """Éléments clés de la phrase (`elements_cles`) absents de la citation.

    Comparaison après normalisation des nombres et des identifiants (valeurs entières : `12`
    n'est pas dans `120`). Les noms propres n'en font pas partie : voir `noms_absents`.
    """
    cle, vus = _extraire(phrase), _extraire(citation, citation=True)
    return (cle.nombres - vus.nombres) | (cle.identifiants - vus.identifiants)


def noms_absents(phrase: str, citation: str) -> set[str]:
    """Noms propres de la phrase (`noms_propres`) que la citation ne contient pas : un indice.

    Un nom est présent si la citation contient le même mot (casse et accents ignorés), ou un mot
    de même préfixe de 5 lettres (variantes simples). Une traduction (Allemagne, Germany) compte
    comme absente : au juge de décider.
    """
    mots = frozenset(m for m, _ in _extraire(citation).mots)
    prefixes = frozenset(m[:PREFIXE_NOM] for m in mots if len(m) >= PREFIXE_NOM)
    return {n for n in _extraire(phrase).noms if not _nom_present(n, mots, prefixes)}
