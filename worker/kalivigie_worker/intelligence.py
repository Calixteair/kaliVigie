"""Passage `intelligence` : NVD, évolution, fiabilité, synthèse, réévaluation, relecture.

Un verrou consultatif (distinct de celui de l'analyse) évite deux passages simultanés. Un budget
de temps borne le passage ; l'arrêt demandé et ce budget sont testés entre les étapes et entre les
lots. Un seul client LLM sert toutes les étapes : s'il se ferme (clé refusée, échecs en série),
les étapes qui en ont besoin se replient et les autres continuent.
"""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field

import psycopg

from .config import Config
from .cve import RapportCve, enrichir
from .db import connect
from .evolution import RapportEvolution, suivre
from .fiabilite import RapportEvaluation, evaluer
from .llm import LlmClient, LlmError
from .packs import Pack
from .relecture import RapportRelecture, relire
from .sujets import LOCK_INTELLIGENCE, cumuler
from .sujets import verrou as _verrou
from .synthese import RapportSynthese, synthetiser

__all__ = ["LOCK_INTELLIGENCE", "RapportIntelligence", "avec_budget", "passer", "verrou"]

log = logging.getLogger(__name__)

LOT_EVOLUTION = 50
LOT_EVALUATION = 200
LOT_SYNTHESE = 10
LOT_RELECTURE = 10


@dataclass
class RapportIntelligence:
    ignore: bool = False  # un autre passage tient le verrou
    interrompu: bool = False  # arrêt demandé ou budget de temps épuisé
    erreurs: int = 0  # étapes interrompues par une erreur
    nvd: RapportCve = field(default_factory=RapportCve)
    evolution: RapportEvolution = field(default_factory=RapportEvolution)
    evaluation: RapportEvaluation = field(default_factory=RapportEvaluation)
    synthese: RapportSynthese = field(default_factory=RapportSynthese)
    reevaluation: RapportEvaluation = field(default_factory=RapportEvaluation)
    relecture: RapportRelecture = field(default_factory=RapportRelecture)


@dataclass(frozen=True)
class _Contexte:
    conn: psycopg.Connection
    client: LlmClient
    config: Config
    packs: Sequence[Pack]
    arret: Callable[[], bool]
    limite: int  # éléments menés à terme au plus par étape

    def lots(self, taille: int) -> _Lots:
        return _Lots(taille, self.limite, self.arret)


@dataclass(frozen=True)
class _Lots:
    taille: int
    plafond: int  # éléments menés à terme au plus par étape
    arret: Callable[[], bool]


def avec_budget(arret: Callable[[], bool], secondes: float) -> Callable[[], bool]:
    """Arrêt demandé, ou budget de temps du passage épuisé."""
    fin = time.monotonic() + secondes
    return lambda: arret() or time.monotonic() >= fin


def verrou(conn: psycopg.Connection) -> AbstractContextManager[bool]:
    """Verrou consultatif de l'intelligence, pris sans attendre ; vrai si obtenu."""
    return _verrou(conn, LOCK_INTELLIGENCE)


def _par_lots[R](total: R, lot: Callable[[int], R], progres: Callable[[R], int], lots: _Lots) -> R:
    """Enchaîne les lots jusqu'à ce qu'un lot n'avance plus, que le plafond soit atteint ou que
    l'arrêt soit demandé. Seuls les éléments sortis de la file comptent comme progrès."""
    fait = 0
    while fait < lots.plafond and not lots.arret():
        un_lot = lot(min(lots.taille, lots.plafond - fait))
        cumuler(total, un_lot)
        if (avance := progres(un_lot)) == 0:
            break
        fait += avance
    return total


def _nvd(c: _Contexte, rapport: RapportIntelligence) -> None:
    """Scores CVSS des CVE des sujets actifs, avant l'évaluation qui s'en sert."""
    rapport.nvd = enrichir(c.conn, c.config, arret=c.arret)


def _evolution(c: _Contexte, rapport: RapportIntelligence) -> None:
    _par_lots(
        rapport.evolution,
        lambda n: suivre(c.conn, c.client, c.config, n, c.arret),
        lambda r: r.sortis,
        c.lots(LOT_EVOLUTION),
    )


def _evaluer(c: _Contexte, total: RapportEvaluation) -> None:
    _par_lots(
        total,
        lambda n: evaluer(c.conn, list(c.packs), c.config, n),
        lambda r: r.evalues,
        c.lots(LOT_EVALUATION),
    )


def _synthese(c: _Contexte, rapport: RapportIntelligence) -> None:
    vus: set[int] = set()  # un sujet en échec ou sauté n'est pas repris par le lot suivant
    _par_lots(
        rapport.synthese,
        lambda n: synthetiser(c.conn, c.client, c.config, c.packs, n, c.arret, vus),
        lambda r: r.resumes + r.vides,
        c.lots(LOT_SYNTHESE),
    )


def _relecture(c: _Contexte, rapport: RapportIntelligence) -> None:
    vus: set[int] = set()
    _par_lots(
        rapport.relecture,
        lambda n: relire(c.conn, c.client, c.config, c.packs, n, c.arret, vus),
        lambda r: r.relus + r.ecartes,
        c.lots(LOT_RELECTURE),
    )


_ETAPES: tuple[tuple[str, Callable[[_Contexte, RapportIntelligence], None]], ...] = (
    ("nvd", _nvd),
    ("évolution", _evolution),
    ("évaluation", lambda c, r: _evaluer(c, r.evaluation)),
    ("synthèse", _synthese),
    (
        "réévaluation",
        lambda c, r: _evaluer(c, r.reevaluation),
    ),  # la contradiction change la fiabilité
    ("relecture", _relecture),
)


def _etapes(c: _Contexte, rapport: RapportIntelligence) -> None:
    """Enchaîne les étapes ; une erreur sur l'une est journalisée sans bloquer la suivante."""
    for nom, action in _ETAPES:
        if c.arret():
            break
        try:
            action(c, rapport)
        except (psycopg.Error, LlmError) as exc:
            rapport.erreurs += 1
            log.warning("intelligence : étape %s en échec (%s)", nom, type(exc).__name__)
    rapport.interrompu = c.arret()


@contextmanager
def _journal(config: Config, journal: psycopg.Connection | None) -> Iterator[psycopg.Connection]:
    """La connexion fournie, ou une connexion ouverte (et fermée) ici."""
    if journal is not None:
        yield journal
        return
    with connect(config.database_url) as propre:
        yield propre


def passer(
    conn: psycopg.Connection,
    config: Config,
    packs: Sequence[Pack],
    arret: Callable[[], bool] = lambda: False,
    journal: psycopg.Connection | None = None,
    limite: int = sys.maxsize,
) -> RapportIntelligence:
    """Un passage complet ; ignoré si un autre processus tient le verrou.

    `limite` : éléments menés à terme au plus par étape (articles triés, sujets évalués, résumés
    écrits ou vides, relectures faites ou écartées) ; les échecs ne comptent pas.

    `journal` : connexion autocommit pour `llm_calls`, hors des transactions des étapes ; ouverte
    ici (et fermée) si elle n'est pas fournie.
    """
    rapport = RapportIntelligence()
    with verrou(conn) as obtenu:
        if not obtenu:
            log.info("intelligence déjà en cours dans un autre processus, passage ignoré")
            rapport.ignore = True
            return rapport
        a_arreter = avec_budget(arret, config.intelligence_budget_s)
        with (
            _journal(config, journal) as jr,
            LlmClient(jr, config.openrouter_api_key, config.llm_budget_mensuel_usd) as client,
        ):
            _etapes(_Contexte(conn, client, config, packs, a_arreter, limite), rapport)
    log.info("intelligence : %s", rapport)
    return rapport
