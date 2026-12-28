"""Synthèse des sujets : résume ceux qui le méritent et ont du nouveau, hors transaction LLM.

Un sujet actif est résumé si son importance atteint le niveau demandé pour l'un de ses domaines
(niveaux des utilisateurs dans `user_packs`, `NIVEAU_PAR_DEFAUT` pour un pack sans ligne et s'il
n'y a aucun utilisateur) et s'il a du nouveau : un événement `nouveau` créé après la dernière
tentative (`resume_tente_le`), et non une date d'article, qui peut être future ou ancienne. Passé
80 % du budget mensuel, seuls les sujets majeurs le sont. Un sujet n'a un résumé que s'il compte
au moins `RESUME_MIN_ARTICLES` articles, sauf s'il est urgent (même définition que la diffusion).

Une tentative en échec incrémente `resume_echecs` : le sujet est retenté aux passages suivants,
jusqu'à `MAX_ECHECS`, puis attend un nouvel événement. L'appel au modèle se fait hors transaction ;
l'écriture tient en une transaction courte.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from .config import Config
from .diffusion.selection import URGENT_SQL
from .llm import BudgetDepasse, LlmClient, LlmError
from .packs import Pack
from .resume import Resume, charger_sujet, resumer

__all__ = ["GARDE_BUDGET", "MAX_ECHECS", "RapportSynthese", "sujets_eligibles", "synthetiser"]

log = logging.getLogger(__name__)

GARDE_BUDGET = (
    0.8  # part du budget mensuel au-delà de laquelle seuls les sujets majeurs sont résumés
)
EPSILON = 1e-6  # `importance` est un real : 0.3 y devient 0.30000001
TYPE_EVENEMENT = "resume"
MAX_ECHECS = 3  # échecs de résumé consécutifs après lesquels le sujet attend du nouveau

# Paramètres : exclus, articles minimum, échecs retentables, packs, seuils, epsilon, limite.
# L'urgent est celui de la diffusion (`URGENT_SQL`).
_ELIGIBLES = (
    "select s.id, s.importance from sujets s "  # noqa: S608 (constante SQL interne)
    "where s.etat = 'actif' and s.id <> all(%s::bigint[]) "
    "and (s.nb_articles >= %s or " + URGENT_SQL + ") "
    "and (s.resume_echecs between 1 and %s or exists (select 1 from evenements_sujet e "
    "where e.sujet_id = s.id and e.type = 'nouveau' "
    "and e.cree_le > coalesce(s.resume_tente_le, '-infinity'))) "
    "and exists (select 1 from unnest(%s::text[], %s::real[]) as t(pack, seuil) "
    "where t.pack = any(s.domaines) and s.importance >= t.seuil - %s) "
    "order by s.importance desc, s.id limit %s"
)


@dataclass
class RapportSynthese:
    resumes: int = 0
    vides: int = 0  # résumés dont toutes les phrases ont été retirées
    sautes_budget: int = 0  # sujets non majeurs laissés de côté par le garde-fou budgétaire
    erreurs: int = 0


def _seuil(config: Config, niveau: str) -> float:
    return {"tout": 0.0, "important": config.seuil_important, "majeur": config.seuil_majeur}[niveau]


_Choix = dict[tuple[int, str], tuple[str, bool]]  # (utilisateur, pack) -> (niveau, actif)


def _choix_utilisateurs(conn: psycopg.Connection) -> tuple[set[int], _Choix]:
    utilisateurs = {int(r[0]) for r in conn.execute("select id from users")}
    lignes = conn.execute("select user_id, pack_id, niveau::text, actif from user_packs")
    return utilisateurs, {(int(u), p): (n, a) for u, p, n, a in lignes}


def _seuils_par_pack(
    conn: psycopg.Connection, config: Config, packs: Sequence[Pack]
) -> dict[str, float]:
    """Importance minimale par domaine : la plus permissive des demandes des utilisateurs.

    Un pack sans ligne pour un utilisateur prend `NIVEAU_PAR_DEFAUT` ; un pack désactivé ne compte
    pas. Sans utilisateur, tous les packs prennent le niveau par défaut.
    """
    utilisateurs, choix = _choix_utilisateurs(conn)
    par_defaut = (config.niveau_par_defaut, True)
    seuils: dict[str, float] = {}
    for pack in packs:
        niveaux = [choix.get((u, pack.id), par_defaut) for u in utilisateurs] or [par_defaut]
        valeurs = [_seuil(config, niveau) for niveau, actif in niveaux if actif]
        if valeurs:
            seuils[pack.id] = min(valeurs)
    return seuils


def sujets_eligibles(
    conn: psycopg.Connection,
    config: Config,
    packs: Sequence[Pack],
    limite: int,
    exclus: Collection[int] = (),
) -> list[tuple[int, float]]:
    """(id, importance) des sujets à résumer, les plus importants d'abord, hors `exclus`.

    Du nouveau : un événement `nouveau` créé après la dernière tentative de résumé, ou une
    tentative en échec qui n'a pas épuisé ses `MAX_ECHECS`. Au moins `resume_min_articles`
    articles, sauf pour un sujet urgent.
    """
    seuils = _seuils_par_pack(conn, config, packs)
    if not seuils:
        log.warning("synthèse : aucun seuil défini (aucun pack actif pour les utilisateurs)")
        return []
    lignes = conn.execute(
        _ELIGIBLES,
        (
            list(exclus),
            config.resume_min_articles,
            MAX_ECHECS - 1,
            list(seuils),
            list(seuils.values()),
            EPSILON,
            limite,
        ),
    ).fetchall()
    return [(int(i), float(imp)) for i, imp in lignes]


def _garde_budget(client: LlmClient, config: Config) -> bool:
    """Vrai quand la dépense du mois dépasse 80 % du budget."""
    return client.depense_du_mois() > GARDE_BUDGET * config.llm_budget_mensuel_usd


def _horloge(conn: psycopg.Connection) -> datetime:
    """Heure de la base, relevée avant l'appel : un événement créé pendant l'appel reste neuf."""
    return conn.execute("select clock_timestamp()").fetchone()[0]  # type: ignore[index]


def _marquer_vide(conn: psycopg.Connection, sujet_id: int, debut: datetime) -> None:
    """Tentative aboutie sans résumé : `resume_le` et le résumé précédent restent intacts."""
    conn.execute(
        "update sujets set resume_tente_le = %s, resume_echecs = 0 where id = %s",
        (debut, sujet_id),
    )


def _echouer(conn: psycopg.Connection, sujet_id: int, debut: datetime) -> None:
    conn.execute(
        "update sujets set resume_tente_le = %s, resume_echecs = least(resume_echecs + 1, 100) "
        "where id = %s",
        (debut, sujet_id),
    )


def _enregistrer(conn: psycopg.Connection, sujet_id: int, res: Resume, debut: datetime) -> None:
    phrases = [asdict(p) for p in res.phrases]
    with conn.transaction():
        conn.execute(
            "update sujets set resume = %s, titre = coalesce(nullif(%s, ''), titre), "
            "resume_verifie = %s, fidelite_controlee = %s, phrases_retirees = %s, "
            "contradiction = %s, resume_le = now(), resume_tente_le = %s, resume_echecs = 0, "
            "relecture_echecs = 0 where id = %s",
            (
                Jsonb(phrases),
                res.titre,
                res.verifie,
                res.fidelite_controlee,
                res.retirees,
                res.contradiction,
                debut,
                sujet_id,
            ),
        )
        conn.execute(
            "insert into evenements_sujet (sujet_id, type, description) values (%s, %s, %s)",
            (sujet_id, TYPE_EVENEMENT, f"résumé de {len(phrases)} phrase(s)"),
        )


def _resumer_un(
    conn: psycopg.Connection,
    client: LlmClient,
    config: Config,
    sujet_id: int,
    debut: datetime,
    rapport: RapportSynthese,
) -> None:
    """Résume un sujet ; lève `ValueError` ou `LlmError` si rien n'a pu être produit."""
    charge = charger_sujet(conn, sujet_id)
    if charge is None:
        return
    sujet, articles = charge
    res = resumer(
        client,
        sujet,
        articles,
        modele=config.llm_modele_resume,
        raisonnement=config.llm_raisonnement_resume,
        modele_fidelite=config.llm_modele_fidelite,
        raisonnement_fidelite=config.llm_raisonnement_juge,
    )
    if res.phrases:
        _enregistrer(conn, sujet_id, res, debut)
        rapport.resumes += 1
        return
    log.warning("sujet %d : résumé vide, %d phrase(s) retirée(s)", sujet_id, res.retirees)
    _marquer_vide(conn, sujet_id, debut)
    rapport.vides += 1


def _noter_echec(
    conn: psycopg.Connection, sujet_id: int, debut: datetime, rapport: RapportSynthese
) -> None:
    rapport.erreurs += 1
    try:
        _echouer(conn, sujet_id, debut)
    except psycopg.Error:
        log.exception("sujet %d : échec de résumé non enregistré", sujet_id)


def _traiter(
    conn: psycopg.Connection,
    client: LlmClient,
    config: Config,
    sujet_id: int,
    rapport: RapportSynthese,
) -> bool:
    """Une tentative, ses échecs comptés ; faux si le lot doit s'arrêter (budget, LLM fermé)."""
    debut = _horloge(conn)
    try:
        _resumer_un(conn, client, config, sujet_id, debut, rapport)
    except BudgetDepasse:
        log.info("synthèse interrompue : budget mensuel atteint")
        return False
    except (ValueError, LlmError) as exc:
        if isinstance(exc, LlmError) and not client.actif:  # indisponibilité globale : pas un échec
            return False
        log.warning("sujet %d : pas de résumé (%s : %s)", sujet_id, type(exc).__name__, exc)
        _noter_echec(conn, sujet_id, debut, rapport)
    except Exception:
        log.exception("sujet %d : résumé en erreur", sujet_id)
        _noter_echec(conn, sujet_id, debut, rapport)
    return True


def synthetiser(
    conn: psycopg.Connection,
    client: LlmClient,
    config: Config,
    packs: Sequence[Pack],
    limite: int,
    arret: Callable[[], bool] = lambda: False,
    exclus: set[int] | None = None,
) -> RapportSynthese:
    """Résume jusqu'à `limite` sujets éligibles, l'arrêt demandé étant testé entre deux sujets.

    `exclus` : sujets déjà vus pendant le passage (réussis, en échec ou sautés par le garde-fou),
    complété ici pour qu'un lot suivant ne les reprenne pas. Le garde-fou budgétaire est relu à
    chaque sujet non majeur : la dépense croît pendant le lot.
    """
    rapport = RapportSynthese()
    if not client.actif:
        log.info("synthèse ignorée : LLM indisponible")
        return rapport
    vus = exclus if exclus is not None else set()
    for sujet_id, importance in sujets_eligibles(conn, config, packs, limite, vus):
        if arret() or not client.actif:
            break
        vus.add(sujet_id)
        if importance < config.seuil_majeur - EPSILON and _garde_budget(client, config):
            rapport.sautes_budget += 1
        elif not _traiter(conn, client, config, sujet_id, rapport):
            break
    return rapport
