"""Évolution des sujets : chaque article rattaché apporte-t-il du nouveau ? (docs/p4-contrat.md)

Le premier article d'un sujet apporte par définition ; un article d'une source KEV aussi, sans
LLM. Il n'est plus urgent d'office : l'urgence d'une CVE vient de la criticité opérationnelle
(`criticite.py`), calculée à l'évaluation. Les autres passent par le tri LLM, qui les compare au
résumé du sujet ou, à défaut, aux titres des articles précédents. Sans LLM, `apporte` reste NULL,
le tri est sauté et le reste du passage continue. Un article dont le tri échoue trois fois est
écarté. Les sujets non actifs sont soldés sans LLM. L'appel LLM se fait hors transaction. Le
texte libre `urgent_si` des packs n'est pas exploité en V0.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

import psycopg

from .config import Config
from .dates import date_ref_sql
from .fiabilite import sources_du_sujet
from .llm import BudgetDepasse, LlmClient, LlmDesactive, LlmError
from .tri import ArticleTri, ResultatTri, SujetTri, trier

__all__ = ["RapportEvolution", "suivre"]

log = logging.getLogger(__name__)

PRECEDENTS = 5  # titres d'articles montrés au tri quand le sujet n'a pas de résumé
MAX_ECHECS_TRI = 3  # échecs du tri LLM au bout desquels l'article est écarté
APPORT_PREMIER = "nouveau sujet"
APPORT_KEV = "ajout au catalogue KEV"
APPORT_IMPOSSIBLE = "tri impossible"
APPORT_DORMANT = "sujet dormant"
CONNECTEURS_KEV = frozenset(
    {"cisa_kev"}
)  # un article de ces sources apporte sans passer par le tri


@dataclass
class RapportEvolution:
    tries: int = 0  # articles jugés par le LLM
    nouveaux: int = 0  # articles qui apportent du nouveau (premiers articles compris)
    redites: int = 0
    urgents: int = 0
    replis: int = 0  # articles laissés en attente (LLM absent ou tri en échec)
    erreurs: int = 0
    abandons: int = 0  # articles écartés après trois échecs du tri
    dormants: int = 0  # articles soldés parce que leur sujet n'est plus actif

    @property
    def sortis(self) -> int:
        """Articles sortis de la file : seuls comptent comme progrès."""
        return self.nouveaux + self.redites + self.abandons + self.dormants


@dataclass(frozen=True)
class _Article:
    id: int
    titre: str
    debut: str
    date: datetime  # date de référence bornée
    kev: bool
    en_attente: bool


@dataclass
class _Passage:
    conn: psycopg.Connection
    client: LlmClient
    config: Config
    arret: Callable[[], bool]
    restant: int  # articles qu'il reste le droit de traiter
    rapport: RapportEvolution = field(default_factory=RapportEvolution)
    llm_ok: bool = True


def _solder_dormants(conn: psycopg.Connection) -> int:
    """Articles en attente d'un sujet non actif : redites, sans LLM."""
    with conn.transaction():
        cur = conn.execute(
            "update sujet_articles sa set apporte = false, apport = %s from sujets s"
            " where s.id = sa.sujet_id and s.etat <> 'actif' and sa.apporte is null",
            (APPORT_DORMANT,),
        )
    return cur.rowcount


def _sujets_en_attente(conn: psycopg.Connection, limite: int) -> list[int]:
    """Sujets actifs ayant des articles en attente, les plus récemment actifs d'abord."""
    requete = f"""
        select sa.sujet_id from sujet_articles sa join articles a on a.id = sa.article_id
        join sujets s on s.id = sa.sujet_id where sa.apporte is null and s.etat = 'actif'
        group by sa.sujet_id order by max({date_ref_sql("a")}) desc, sa.sujet_id desc limit %s
        """  # noqa: S608 (expression SQL constante)
    rows = conn.execute(requete, (limite,)).fetchall()
    return [r[0] for r in rows]


def _charger(conn: psycopg.Connection, sujet_id: int) -> tuple[list[_Article], bool]:
    """Articles du sujet par date, et vrai si l'un d'eux a déjà été jugé."""
    ref = date_ref_sql("a")
    rows = conn.execute(
        f"select a.id, a.titre, left(a.contenu, 1000), {ref},"  # noqa: S608
        " s.connecteur = any(%s), sa.apporte is null, sa.apporte is not null"
        " from sujet_articles sa join articles a on a.id = sa.article_id"
        " join sources s on s.id = a.source_id where sa.sujet_id = %s"
        f" order by {ref}, a.id",
        (sorted(CONNECTEURS_KEV), sujet_id),
    ).fetchall()
    articles = [_Article(r[0], r[1], r[2], r[3], bool(r[4]), r[5]) for r in rows]
    return articles, any(r[6] for r in rows)


def _texte_resume(conn: psycopg.Connection, sujet_id: int) -> tuple[str, str | None]:
    row = conn.execute("select titre, resume from sujets where id = %s", (sujet_id,)).fetchone()
    phrases = [p.get("phrase", "") for p in row[1] if isinstance(p, dict)]
    return row[0], " ".join(p for p in phrases if p) or None


def _ecrire(
    conn: psycopg.Connection, sujet_id: int, article: _Article, verdict: ResultatTri
) -> bool:
    """Une transaction courte ; renvoie faux si l'article a été jugé entre-temps."""
    with conn.transaction():
        cur = conn.execute(
            "update sujet_articles set apporte = %s, apport = %s, urgent = %s"
            " where sujet_id = %s and article_id = %s and apporte is null",
            (verdict.apporte, verdict.quoi, verdict.urgent, sujet_id, article.id),
        )
        if cur.rowcount == 0 or not verdict.apporte:
            return cur.rowcount > 0
        conn.execute(
            "insert into evenements_sujet (sujet_id, type, description, article_id, cree_le)"
            " values (%s, 'nouveau', %s, %s, now())",
            (sujet_id, verdict.quoi, article.id),
        )
        conn.execute(
            "update sujets set dernier_nouveau_le = greatest(dernier_nouveau_le, %s),"
            " maj_le = now() where id = %s",
            (article.date, sujet_id),
        )
    return True


def _echec_tri(p: _Passage, sujet_id: int, article: _Article) -> None:
    """Compte un échec du tri ; au bout de `MAX_ECHECS_TRI`, l'article est écarté."""
    with p.conn.transaction():
        row = p.conn.execute(
            "update sujet_articles set tri_echecs = tri_echecs + 1,"
            " apporte = case when tri_echecs + 1 >= %(max)s then false end,"
            " apport = case when tri_echecs + 1 >= %(max)s then %(quoi)s else apport end"
            " where sujet_id = %(sujet)s and article_id = %(article)s and apporte is null"
            " returning tri_echecs",
            {
                "max": MAX_ECHECS_TRI,
                "quoi": APPORT_IMPOSSIBLE,
                "sujet": sujet_id,
                "article": article.id,
            },
        ).fetchone()
    if row and row[0] >= MAX_ECHECS_TRI:
        p.rapport.abandons += 1
        log.error(
            "tri : article %s du sujet %s écarté après %s échecs", article.id, sujet_id, row[0]
        )
    else:
        p.rapport.replis += 1


def _llm_coupe(p: _Passage, exc: Exception) -> None:
    if p.llm_ok:
        log.warning("tri : LLM indisponible (%s), les tris restants attendent", type(exc).__name__)
    p.llm_ok = False
    p.rapport.replis += 1


def _corrobore(conn: psycopg.Connection, sujet_id: int) -> bool:
    """Source officielle ou primaire, ou au moins deux sources indépendantes dans le sujet."""
    sources, _ = sources_du_sujet(conn, sujet_id)
    return any(s.niveau == "officiel" or s.primaire for s in sources) or (
        len({s.cle for s in sources}) >= 2
    )


def _tri_llm(p: _Passage, sujet_id: int, sujet: SujetTri, article: _Article) -> ResultatTri | None:
    """Verdict du tri ; None si l'article reste en attente."""
    if not p.llm_ok:
        p.rapport.replis += 1
        return None
    try:
        verdict = trier(
            p.client,
            sujet,
            ArticleTri(article.titre, article.debut, article.id),
            p.config.llm_modele_tri,
            sujet_id,
            p.config.llm_raisonnement_tri,
        )
    except (LlmDesactive, BudgetDepasse) as exc:
        _llm_coupe(p, exc)
        return None
    except LlmError as exc:
        if p.client.ferme:
            _llm_coupe(p, exc)
        else:
            log.warning("tri : article %s du sujet %s en échec (%s)", article.id, sujet_id, exc)
            _echec_tri(p, sujet_id, article)
        return None
    p.rapport.tries += 1
    if verdict.urgent and not _corrobore(p.conn, sujet_id):
        log.info("tri : urgence du sujet %s non corroborée, retirée", sujet_id)
        return ResultatTri(verdict.apporte, verdict.quoi, False)
    return verdict


def _verdict(
    p: _Passage, sujet_id: int, sujet: SujetTri, article: _Article, premier: bool
) -> ResultatTri | None:
    if premier:
        return ResultatTri(True, APPORT_PREMIER, False)
    if article.kev:
        return ResultatTri(True, APPORT_KEV, False)
    return _tri_llm(p, sujet_id, sujet, article)


def _compter(rapport: RapportEvolution, verdict: ResultatTri) -> None:
    rapport.nouveaux += verdict.apporte
    rapport.redites += not verdict.apporte
    rapport.urgents += verdict.urgent


def _traiter_sujet(p: _Passage, sujet_id: int) -> None:
    articles, deja_juge = _charger(p.conn, sujet_id)
    titre, resume = _texte_resume(p.conn, sujet_id)
    for i, article in enumerate(articles):
        if not article.en_attente:
            continue
        if p.restant <= 0 or p.arret():
            return
        p.restant -= 1
        precedents = tuple(a.titre for a in articles[max(0, i - PRECEDENTS) : i])
        verdict = _verdict(p, sujet_id, SujetTri(titre, resume, precedents), article, not deja_juge)
        if verdict is None:
            continue
        if _ecrire(p.conn, sujet_id, article, verdict):
            _compter(p.rapport, verdict)
        deja_juge = True


def suivre(
    conn: psycopg.Connection,
    client: LlmClient,
    config: Config,
    limite: int = 50,
    arret: Callable[[], bool] = lambda: False,
) -> RapportEvolution:
    """Juge au plus `limite` articles en attente, sujets actifs les plus récents d'abord.

    `arret` est testé entre deux articles. Sans LLM, seuls les tris sont sautés.
    """
    p = _Passage(conn, client, config, arret, limite)
    try:
        p.rapport.dormants = _solder_dormants(conn)
    except psycopg.Error:
        p.rapport.erreurs += 1
        log.exception("évolution : sujets dormants non soldés")
    for sujet_id in _sujets_en_attente(conn, limite):
        if p.restant <= 0 or arret():
            break
        try:
            _traiter_sujet(p, sujet_id)
        except psycopg.Error:
            p.rapport.erreurs += 1
            log.exception("évolution : sujet %s en erreur", sujet_id)
    log.info("évolution des sujets : %s", p.rapport)
    return p.rapport
