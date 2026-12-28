"""Criticité opérationnelle d'un sujet : gravité (CVSS, exploitation) × exposition (inventaire).

Règle (docs/p4-contrat.md, « Criticité opérationnelle ») : `criticite`, `urgent` et
`produits_concernes` sont des fonctions pures. Gravité et urgence se calculent **par CVE** ;
`evaluer_sujet` en tire le niveau maximal et le « ou » des urgences, que `fiabilite.evaluer`
écrit. Un score et une exploitation de CVE différentes ne se mélangent jamais.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

import psycopg

from .entites import motif_mot, normaliser
from .inventaire import Produit

__all__ = [
    "MOTS_COURANTS",
    "SEUIL_CRITIQUE",
    "SEUIL_ELEVEE",
    "SEUIL_MOYENNE",
    "Criticite",
    "GROUPE_HIBP",
    "RAISON_REVENDICATION",
    "ConfirmationFuite",
    "concerne",
    "criticite",
    "evaluer_sujet",
    "motif_confirmation",
    "produits_concernes",
    "urgent",
    "urgent_fuite",
]

SEUIL_CRITIQUE = 9.0
SEUIL_ELEVEE = 7.0
SEUIL_MOYENNE = 4.0
_RANG = {"faible": 0, "moyenne": 1, "elevee": 2, "critique": 3}
_LIBELLES = {"critique": "Critique", "elevee": "Élevée", "moyenne": "Moyenne", "faible": "Faible"}


def criticite(cvss: float | None, exploitee: bool) -> str | None:
    """`critique`, `elevee`, `moyenne`, `faible`, ou None sans CVSS ni exploitation connue."""
    if cvss is None:
        return "elevee" if exploitee else None
    if cvss >= SEUIL_CRITIQUE and exploitee:
        return "critique"
    if cvss >= SEUIL_ELEVEE:
        return "elevee"
    return "moyenne" if cvss >= SEUIL_MOYENNE else "faible"


# Noms de produits qui sont aussi des mots courants (français ou anglais), sous forme normalisée.
# Un tel nom ne compte que dans un titre brut, écrit avec la casse de l'inventaire, et avec un autre
# indice : « Edge » dans « Attackers target edge devices » ne désigne pas le navigateur.
MOTS_COURANTS = frozenset(
    {
        "access", "azure", "chrome", "cloud", "defender", "drive", "edge", "exchange", "go",
        "mail", "notes", "office", "outlook", "project", "python", "ruby", "rust", "signal",
        "spring", "store", "swift", "teams", "vault", "windows", "word", "zoom",
    }
)  # fmt: skip


def _ambigu(nom: str) -> bool:
    return normaliser(nom) in MOTS_COURANTS


def _trouve(nom: str, texte: str) -> bool:
    """Le nom figure en mots entiers dans `texte`, déjà passé par `normaliser`."""
    motif = motif_mot(nom)
    return bool(motif and motif.search(texte))


def _editeurs(produit: Produit, mot: str) -> list[str]:
    """Reste des noms composés du produit autour d'un mot ambigu : « microsoft » pour
    « Microsoft Exchange » et « exchange »."""
    reste = []
    for nom in (produit.nom, *produit.alias):
        mots = normaliser(nom).split()
        if len(mots) > 1 and mot in mots:
            reste.append(" ".join(m for m in mots if m != mot))
    return reste


def _titre_corrobore(produit: Produit, nom: str, titre: str) -> bool:
    """Nom ambigu écrit dans le titre brut avec sa casse, et nom d'éditeur dans le même titre."""
    brut = motif_mot(nom, casse=True)
    if not brut or not brut.search(titre):
        return False
    plie = normaliser(titre)
    return any(_trouve(e, plie) for e in _editeurs(produit, normaliser(nom)))


def _concerne_produit(produit: Produit, texte: str, titres: Sequence[str]) -> bool:
    noms = [n for n in (produit.nom, *produit.alias) if n.strip()]
    if any(_trouve(n, texte) for n in noms if not _ambigu(n)):
        return True
    return any(_titre_corrobore(produit, n, t) for n in noms if _ambigu(n) for t in titres)


def produits_concernes(
    termes: Iterable[str], titres: Iterable[str], inventaire: Sequence[Produit]
) -> list[str]:
    """Produits de l'inventaire présents dans les termes ou les titres, dans l'ordre de
    l'inventaire. Mots entiers, sans casse, accents ni différence de blancs ; un nom courant
    (`MOTS_COURANTS`) exige la casse et un autre indice dans le titre."""
    titres = list(titres)
    texte = normaliser("\n".join([*termes, *titres]))
    return [p.nom for p in inventaire if _concerne_produit(p, texte, titres)]


def concerne(termes: Iterable[str], titres: Iterable[str], inventaire: Sequence[Produit]) -> bool:
    """Un produit de l'inventaire apparaît dans les entités (termes) ou les titres du sujet."""
    return bool(produits_concernes(termes, titres, inventaire))


def urgent(niveau: str | None, cvss: float | None, exploitee: bool, concerne: bool) -> bool:
    """Urgent seulement si l'inventaire est concerné, et si critique ou élevée, ou si CVSS >= 4 et
    exploitée. Une CVE critique qui ne touche aucun produit reste visible, sans alerte immédiate."""
    if not concerne:
        return False
    return niveau in ("critique", "elevee") or (
        exploitee and cvss is not None and cvss >= SEUIL_MOYENNE
    )


# Groupe des sources Have I Been Pwned (packs/fuites.yaml) : une fuite qu'il liste est vérifiée.
GROUPE_HIBP = "Have I Been Pwned"
RAISON_REVENDICATION = "Revendication non confirmée"
SOURCES_CONFIRMATION = 2


@dataclass(frozen=True)
class ConfirmationFuite:
    """Ce que l'on sait d'une fuite pour la confirmer : sources, fiabilité déjà calculée."""

    hibp: bool
    sources_independantes: int
    fiabilite: str


def motif_confirmation(c: ConfirmationFuite) -> str | None:
    """Pourquoi la fuite est confirmée, ou None pour une simple revendication : une source Have I
    Been Pwned, ou au moins 2 sources indépendantes, ou une fiabilité qui n'est pas `rouge`."""
    if c.hibp:
        return "Have I Been Pwned"
    if c.sources_independantes >= SOURCES_CONFIRMATION:
        return f"{c.sources_independantes} sources indépendantes"
    if c.fiabilite != "rouge":
        return f"fiabilité {c.fiabilite}"
    return None


def urgent_fuite(concerne: bool, confirmee: bool) -> bool:
    """Une fuite est urgente si elle touche un service de l'inventaire et qu'elle est confirmée."""
    return concerne and confirmee


@dataclass(frozen=True)
class Criticite:
    """Résultat pour un sujet : niveau, exposition, urgence et raisons lisibles."""

    niveau: str | None = None
    concerne: bool = False
    urgent: bool = False
    raisons: list[str] = field(default_factory=list)
    # Vrai quand l'urgence vient d'une règle (pas du LLM) alors qu'il n'y a pas de niveau : fuites.
    urgence_regle: bool = False


@dataclass(frozen=True)
class InfoCve:
    cve: str
    cvss: float | None
    exploitee: bool
    rancongiciel: bool

    @property
    def niveau(self) -> str | None:
        return criticite(self.cvss, self.exploitee)

    def cle(self) -> tuple[int, bool, float]:
        """Ordre de retenue : niveau, puis exploitée, puis score."""
        niveau = self.niveau
        return (_RANG[niveau] if niveau else -1, self.exploitee, self.cvss or 0.0)


def _infos_cve(conn: psycopg.Connection, sujet_id: int) -> list[InfoCve]:
    """Les CVE du sujet avec ce que l'on en sait ; une CVE sans information a un niveau NULL."""
    rows = conn.execute(
        "select e.valeur, i.cvss, coalesce(i.kev, false), coalesce(i.rancongiciel, false)"
        " from sujet_entites e left join cve_infos i on i.cve = e.valeur"
        " where e.sujet_id = %s and e.type = 'cve' order by e.valeur",
        (sujet_id,),
    ).fetchall()
    return [InfoCve(*r) for r in rows]


def _textes(conn: psycopg.Connection, sujet_id: int) -> tuple[list[str], list[str]]:
    rows = conn.execute(
        "select a.titre, a.entites->'termes' from sujet_articles sa"
        " join articles a on a.id = sa.article_id where sa.sujet_id = %s",
        (sujet_id,),
    ).fetchall()
    termes = [t for r in rows if isinstance(r[1], list) for t in r[1] if isinstance(t, str)]
    return termes, [r[0] for r in rows]


def _raison_gravite(info: InfoCve, niveau: str) -> str:
    score = f"CVSS {info.cvss:.1f}".replace(".", ",") if info.cvss is not None else "CVSS inconnu"
    parts = [info.cve, score]
    if info.exploitee:
        parts.append("exploitée activement")
    if info.rancongiciel:
        parts.append("utilisée par des rançongiciels")
    return f"{_LIBELLES[niveau]} : {', '.join(parts)}"


def _evaluer_fuite(
    conn: psycopg.Connection,
    sujet_id: int,
    inventaire: Sequence[Produit],
    confirmation: ConfirmationFuite,
) -> Criticite:
    """Fuite sans CVE : exposition, confirmation, urgence. Pas de niveau (pas de CVSS)."""
    termes, titres = _textes(conn, sujet_id)
    produits = produits_concernes(termes, titres, inventaire)
    motif = motif_confirmation(confirmation)
    raisons = [f"Te concerne : {', '.join(produits)} (ton inventaire)"] if produits else []
    raisons.append(f"Fuite confirmée ({motif})" if motif else RAISON_REVENDICATION)
    urgence = urgent_fuite(bool(produits), motif is not None)
    return Criticite(None, bool(produits), urgence, raisons, urgence_regle=True)


def evaluer_sujet(
    conn: psycopg.Connection,
    sujet_id: int,
    inventaire: Sequence[Produit],
    fuite: ConfirmationFuite | None = None,
) -> Criticite:
    """Criticité, exposition et urgence d'un sujet.

    Pour un sujet qui porte une CVE, niveau et urgence viennent de chaque CVE prise seule : niveau
    maximal, « ou » des urgences. Sans CVSS ni KEV pour aucune, pas de criticité. Un sujet du
    domaine `fuites` sans CVE (`fuite` renseignée) reçoit l'exposition et la règle des fuites.
    """
    cves = _infos_cve(conn, sujet_id)
    if not cves:
        return _evaluer_fuite(conn, sujet_id, inventaire, fuite) if fuite else Criticite()
    termes, titres = _textes(conn, sujet_id)
    produits = produits_concernes(termes, titres, inventaire)
    urgence = any(urgent(c.niveau, c.cvss, c.exploitee, bool(produits)) for c in cves)
    retenue = max(cves, key=InfoCve.cle)
    niveau = retenue.niveau
    raisons = [_raison_gravite(retenue, niveau)] if niveau else []
    if produits:
        raisons.append(f"Te concerne : {', '.join(produits)} (ton inventaire)")
    return Criticite(niveau, bool(produits), urgence, raisons)
