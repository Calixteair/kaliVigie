"""Fiabilité et importance des sujets, par règles pures sans LLM (docs/p4-contrat.md).

`fiabilite` et `importance` ne touchent pas la base ; `evaluer` lit les sujets touchés depuis leur
dernière évaluation et écrit le résultat.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from urllib.parse import urlsplit

import psycopg
from psycopg.types.json import Jsonb

from .config import Config
from .criticite import GROUPE_HIBP, ConfirmationFuite, Criticite, evaluer_sujet
from .inventaire import MARQUEUR_INVENTAIRE, Produit, charger
from .packs import Pack

__all__ = [
    "BASE_IMPORTANCE",
    "BONUS_PRIMAIRE",
    "BONUS_URGENT",
    "HOTES_AGREGATION",
    "RapportEvaluation",
    "SourceInfo",
    "camp",
    "cle_independance",
    "evaluer",
    "fiabilite",
    "importance",
    "sources_du_sujet",
]

log = logging.getLogger(__name__)

# Coefficients de l'importance (nombre de sources indépendantes -> base), à exposer dans la config.
BASE_IMPORTANCE = ((5, 0.7), (3, 0.55), (2, 0.4), (1, 0.1))  # (à partir de, base)
BONUS_PRIMAIRE = 0.2
BONUS_URGENT = 0.2
SOURCES_VERTES = (
    3  # sources indépendantes qui confirment, avec une source officielle ou de référence
)
DOMAINES_ORIGINE = frozenset({"geopolitique"})  # où le plafond « une seule partie » s'applique
# Toute source rattachée à un pays (officielle, agence ou média d'État, média public ou privé) parle
# pour ce pays ; ONU, OSINT et think tanks n'ont pas de camp.
_CAMP = re.compile(
    r"(?:officiel|agence d'état|média d'état|média public|média privé) ([a-z]{2})", re.IGNORECASE
)
DOMAINE_FUITES = "fuites"
RAISON_UNE_PARTIE = "une seule partie s'exprime"
NIVEAUX_FIABLES = frozenset({"officiel", "reference"})
# Hôtes qui hébergent les flux de plusieurs éditeurs : l'éditeur est le premier segment du chemin.
HOTES_AGREGATION = (
    "feeds.feedburner.com",
    "raw.githubusercontent.com",
    "*.substack.com",
    "news.google.com",
)
ORIGINE_ONU = "ONU"
# Vocabulaire des libellés d'`origine` (packs/README.md) ; un libellé hors liste est signalé.
_ORIGINE_CONNUE = re.compile(
    r"ONU|OSINT|(?:officiel|agence d'état|média d'état|média public|média privé) [a-z]{2}"
    r"|think tank (?:[a-z]{2}|int)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SourceInfo:
    """Une source d'un sujet : `cle` est son groupe, ou à défaut l'hôte de son URL."""

    nom: str
    niveau: str
    primaire: bool
    origine: str | None
    cle: str


@dataclass
class RapportEvaluation:
    evalues: int = 0
    erreurs: int = 0


def camp(origine: str | None) -> str | None:
    """Pays dont parle une origine officielle ou d'État (« officiel RU » -> « RU »), sinon None."""
    if not origine:
        return None
    trouve = _CAMP.fullmatch(origine.strip().replace("’", "'"))
    return trouve.group(1).upper() if trouve else None


def _independantes(sources: list[SourceInfo]) -> int:
    return len({s.cle for s in sources})


def _primaire_officielle(sources: list[SourceInfo]) -> SourceInfo | None:
    return next((s for s in sources if s.primaire and s.niveau == "officiel"), None)


def _primaire_fiable(sources: list[SourceInfo]) -> SourceInfo | None:
    """Source primaire `officiel` ou `reference` (la première officielle l'emporte)."""
    return _primaire_officielle(sources) or next(
        (s for s in sources if s.primaire and s.niveau == "reference"), None
    )


def _une_seule_partie(sources: list[SourceInfo]) -> bool:
    camps = {camp(s.origine) for s in sources}
    return len(camps) == 1 and None not in camps


def _confirmee_hors_camp(sources: list[SourceInfo]) -> bool:
    """Une source de référence, de l'ONU ou officielle d'un autre camp confirme ce qu'un camp
    affirme ; un simple média d'un autre pays qui relaie l'affirmation ne la confirme pas."""
    camps = {c for s in sources if s.niveau in NIVEAUX_FIABLES and (c := camp(s.origine))}
    return (
        any(s.niveau == "reference" or (s.origine or "").strip() == ORIGINE_ONU for s in sources)
        or len(camps) >= 2
    )


def _signaler_origines(sources: list[SourceInfo]) -> None:
    for origine in {s.origine for s in sources if s.origine}:
        if not _ORIGINE_CONNUE.fullmatch(origine.strip().replace("’", "'")):
            log.warning("origine hors vocabulaire : %r", origine)


def _couleur(sources: list[SourceInfo], contradiction: bool) -> str:
    n = _independantes(sources)
    fiable = any(s.niveau in NIVEAUX_FIABLES for s in sources)
    if contradiction or (n == 1 and not fiable):
        return "rouge"
    if _primaire_fiable(sources) or (n >= SOURCES_VERTES and fiable):
        return "verte"
    return "orange"


def _raisons(sources: list[SourceInfo], contradiction: bool, couleur: str) -> list[str]:
    n = _independantes(sources)
    raisons = ["sources contradictoires"] if contradiction else []
    primaire = _primaire_fiable(sources)
    if primaire:
        genre = "officielle" if primaire.niveau == "officiel" else "de référence"
        raisons.append(f"source primaire {genre} ({primaire.nom})")
    if n >= 2:
        raisons.append(f"{n} sources indépendantes")
    elif n == 1:
        raisons.append("une seule source")
    if couleur == "rouge" and n == 1 and not contradiction:
        raisons.append("ni officielle ni de référence")
    if couleur == "orange" and not primaire:
        raisons.append("confirmation insuffisante")
    return raisons


def _plafond_origine(sources: list[SourceInfo], couleur: str, raisons: list[str]) -> str:
    """Domaine où l'origine compte : un camp seul, même officiel, ne dépasse pas `orange`."""
    _signaler_origines(sources)
    if _une_seule_partie(sources):
        raisons.append(f"{RAISON_UNE_PARTIE} (sources {camp(sources[0].origine)})")
        return "orange" if couleur == "verte" else couleur
    officielle = _primaire_officielle(sources)
    affirme = couleur == "verte" and camp(officielle.origine if officielle else None)
    if affirme and not _confirmee_hors_camp(sources):
        raisons.append("affirmé par une partie, non confirmé de façon indépendante")
        return "orange"
    return couleur


def fiabilite(
    sources: list[SourceInfo],
    contradiction: bool = False,
    domaines: Iterable[str] = (),
    domaines_origine: frozenset[str] = DOMAINES_ORIGINE,
) -> tuple[str, list[str]]:
    """Couleur (`verte`, `orange`, `rouge`) et raisons courtes en français.

    Dans un domaine où l'origine compte, une source primaire officielle d'un camp ne suffit pas
    pour `verte` : il faut une source de référence, de l'ONU ou d'un autre camp. Sinon `orange`.
    """
    if not sources:
        return "orange", ["aucune source"]
    couleur = _couleur(sources, contradiction)
    raisons = _raisons(sources, contradiction, couleur)
    if domaines_origine & set(domaines):
        couleur = _plafond_origine(sources, couleur, raisons)
    return couleur, raisons


def importance(sources: list[SourceInfo], urgent: bool = False) -> float:
    """Importance de 0 à 1 : sources indépendantes, source primaire, urgence."""
    n = _independantes(sources)
    base = next((valeur for seuil, valeur in BASE_IMPORTANCE if n >= seuil), 0.0)
    base += BONUS_PRIMAIRE if any(s.primaire for s in sources) else 0.0
    base += BONUS_URGENT if urgent else 0.0
    return round(min(1.0, base), 2)


def _cle_hote(url: str) -> str:
    """Hôte de l'URL ; pour un hôte d'agrégation, hôte et premier segment du chemin."""
    parts = urlsplit(url)
    hote = (parts.hostname or url).lower().removeprefix("www.")
    if not any(fnmatchcase(hote, motif) for motif in HOTES_AGREGATION):
        return hote
    segment = next((s for s in parts.path.lower().split("/") if s), "")
    return f"{hote}/{segment}" if segment else hote


def cle_independance(groupe: str | None, url: str) -> str:
    """Clé d'indépendance d'une source : son groupe, à défaut l'hôte de son URL."""
    return groupe or _cle_hote(url)


def _sujets_a_evaluer(conn: psycopg.Connection, limite: int) -> list[int]:
    """Sujets actifs jamais évalués ou touchés depuis. Un changement d'inventaire (marqueur
    `worker_state['inventaire_maj_le']`) ne concerne que les sujets à CVE ou de domaine fuites."""
    rows = conn.execute(
        "select id from sujets s where etat = 'actif' and ("
        " evalue_le is null or resume_le > evalue_le or maj_le > evalue_le"
        " or exists (select 1 from sujet_articles sa where sa.sujet_id = s.id"
        "            and sa.ajoute_le > s.evalue_le)"
        " or exists (select 1 from sujet_entites e join cve_infos i on i.cve = e.valeur"
        "            where e.sujet_id = s.id and e.type = 'cve' and i.maj_le > s.evalue_le)"
        " or (s.evalue_le < (select maj_le from worker_state where cle = %s)"
        "     and (s.domaines @> array[%s::text]"
        "          or exists (select 1 from sujet_entites e"
        "                     where e.sujet_id = s.id and e.type = 'cve'))))"
        " order by id limit %s",
        (MARQUEUR_INVENTAIRE, DOMAINE_FUITES, limite),
    ).fetchall()
    return [r[0] for r in rows]


def sources_du_sujet(conn: psycopg.Connection, sujet_id: int) -> tuple[list[SourceInfo], bool]:
    rows = conn.execute(
        "select s.nom, s.niveau::text, s.primaire, s.origine, s.groupe, s.url,"
        " bool_or(sa.urgent) from sujet_articles sa join articles a on a.id = sa.article_id"
        " join sources s on s.id = a.source_id where sa.sujet_id = %s group by s.id order by s.id",
        (sujet_id,),
    ).fetchall()
    sources = [SourceInfo(r[0], r[1], r[2], r[3], cle_independance(r[4], r[5])) for r in rows]
    return sources, any(r[6] for r in rows)


def _urgence_importance(urgent_llm: bool, crit: Criticite) -> bool:
    """Pour un sujet à criticité (ou une fuite), la règle est la seule source d'urgence."""
    return crit.urgent if crit.niveau is not None or crit.urgence_regle else urgent_llm


def _ecrire_evaluation(
    conn: psycopg.Connection,
    sujet_id: int,
    resultat: tuple[str, list[str], float, int],
    crit: Criticite,
) -> None:
    couleur, raisons, importance_, nb_sources = resultat
    conn.execute(
        "update sujets set fiabilite = %s::fiabilite, fiabilite_raisons = %s, importance = %s,"
        " nb_sources_independantes = %s, criticite = %s, criticite_raisons = %s, concerne = %s,"
        " urgent_criticite = %s, evalue_le = now() where id = %s",
        (
            couleur,
            Jsonb(raisons),
            importance_,
            nb_sources,
            crit.niveau,
            Jsonb(crit.raisons),
            crit.concerne,
            crit.urgent,
            sujet_id,
        ),
    )


def _evaluer_sujet(
    conn: psycopg.Connection,
    sujet_id: int,
    domaines_origine: frozenset[str],
    inventaire: list[Produit],
) -> None:
    with conn.transaction():
        # Verrou avant la lecture des sources : un article rattaché en parallèle n'échappe pas.
        row = conn.execute(
            "select contradiction, domaines from sujets where id = %s for update", (sujet_id,)
        ).fetchone()
        if row is None:
            return
        sources, urgent_llm = sources_du_sujet(conn, sujet_id)
        couleur, raisons = fiabilite(sources, row[0], list(row[1]), domaines_origine)
        fuite = None
        if DOMAINE_FUITES in row[1]:
            fuite = ConfirmationFuite(
                any(s.cle == GROUPE_HIBP for s in sources), _independantes(sources), couleur
            )
        crit = evaluer_sujet(conn, sujet_id, inventaire, fuite)
        urgent = _urgence_importance(urgent_llm, crit)
        resultat = (couleur, raisons, importance(sources, urgent), _independantes(sources))
        _ecrire_evaluation(conn, sujet_id, resultat, crit)


def evaluer(
    conn: psycopg.Connection, packs: list[Pack], config: Config, limite: int = 200
) -> RapportEvaluation:
    """Évalue les sujets actifs jamais évalués ou touchés depuis leur dernière évaluation.

    Un pack qui exige l'origine de ses sources (géopolitique) déclenche le plafond « une seule
    partie » ; sans pack chargé, on garde `DOMAINES_ORIGINE`. `config` n'est pas lu : les
    seuils de niveau (`SEUIL_IMPORTANT`, `SEUIL_MAJEUR`) servent à la synthèse.
    """
    domaines_origine = frozenset(p.id for p in packs if p.exige_origine) or DOMAINES_ORIGINE
    rapport = RapportEvaluation()
    inventaire = charger(conn)
    for sujet_id in _sujets_a_evaluer(conn, limite):
        try:
            _evaluer_sujet(conn, sujet_id, domaines_origine, inventaire)
            rapport.evalues += 1
        except psycopg.Error:
            rapport.erreurs += 1
            log.exception("évaluation : sujet %s en erreur", sujet_id)
    log.info("évaluation des sujets : %s", rapport)
    return rapport
