"""Digest du matin : sujets nouveaux depuis le dernier digest, par mail et par ntfy.

`envoyer_digests` est appelé toutes les 10 minutes : il n'envoie qu'après `DIGEST_HEURE` (heure de
Paris), une fois par jour, par utilisateur et par canal. Un digest vide n'est pas envoyé. Un envoi
n'est journalisé qu'après son succès : en cas de panne, le passage suivant réessaie, une fois.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from ..config import Config
from ..sujets import verrou
from .envois import (
    LOCK_DIFFUSION,
    EnvoiEchec,
    Moyens,
    canal_mail,
    canal_ntfy,
    enregistrer,
    expedier,
)
from .gabarits import Digest, construire
from .selection import Selection, Utilisateur, charger_utilisateurs, selectionner

__all__ = ["RapportDigest", "apercu", "envoyer_digests"]

log = logging.getLogger(__name__)

FENETRE_PREMIER = timedelta(hours=24)  # sans digest précédent : les dernières 24 h
FENETRE_MAX = timedelta(days=7)  # après une longue panne : pas plus d'une semaine

_FENETRE = """select (%(now)s::timestamptz at time zone 'Europe/Paris')::date as jour,
    (date_trunc('day', %(now)s::timestamptz at time zone 'Europe/Paris')
        + make_interval(hours => %(h)s)) at time zone 'Europe/Paris' as debut,
    (select max(envoye_le) from notifications
        where user_id = %(uid)s and canal = %(canal)s::canal_notification
            and type = 'digest') as dernier"""


@dataclass
class RapportDigest:
    envoyes: int = 0
    vides: int = 0  # digest sans nouveau : rien n'est envoyé
    erreurs: int = 0  # envois en échec (réessayés au passage suivant)
    ignore: bool = False  # un autre processus envoie, ou l'adresse de l'app manque


@dataclass(frozen=True)
class _Echeance:
    jour: date
    due: bool  # l'heure est passée et rien n'est parti aujourd'hui
    depuis: datetime  # début de la fenêtre de nouveauté


def _echeance(
    conn: psycopg.Connection, config: Config, user_id: int, canal: str, maintenant: datetime
) -> _Echeance:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _FENETRE, {"now": maintenant, "h": config.digest_heure, "uid": user_id, "canal": canal}
        )
        r = cur.fetchone()
    assert r is not None  # noqa: S101  (select d'une ligne sans from)
    dernier = r["dernier"]
    depuis = max(dernier or maintenant - FENETRE_PREMIER, maintenant - FENETRE_MAX)
    due = maintenant >= r["debut"] and (dernier is None or dernier < r["debut"])
    return _Echeance(r["jour"], due, depuis)


def _canaux(config: Config, u: Utilisateur) -> list[str]:
    canaux = []
    if u.digest_mail and canal_mail(config, u):
        canaux.append("mail")
    if u.digest_ntfy and canal_ntfy(config, u):
        canaux.append("ntfy")
    return canaux


def _un_canal(
    conn: psycopg.Connection,
    config: Config,
    u: Utilisateur,
    canal: str,
    quand: tuple[datetime, bool],
    moyens: Moyens,
    rapport: RapportDigest,
) -> None:
    maintenant, force = quand
    ech = _echeance(conn, config, u.id, canal, maintenant)
    if not (ech.due or force):
        return
    selection = selectionner(conn, config, u.id, ech.depuis)
    if not selection.sujets:
        rapport.vides += 1
        return
    contenu = construire(config.origine_app or "", ech.jour, selection)
    try:
        expedier(
            config, u, canal, contenu, clic=f"{config.origine_app}/", priorite=3, moyens=moyens
        )
    except EnvoiEchec:
        rapport.erreurs += 1
        log.warning("digest : échec d'envoi (utilisateur %d, canal %s)", u.id, canal)
        return
    enregistrer(conn, maintenant, (u.id, None), canal, "digest")
    rapport.envoyes += 1


def envoyer_digests(
    conn: psycopg.Connection,
    config: Config,
    moyens: Moyens | None = None,
    *,
    maintenant: datetime | None = None,
    user_id: int | None = None,
    force: bool = False,
) -> RapportDigest:
    """Envoie les digests dus. `force` ignore l'heure et le « déjà envoyé » (avec `user_id`)."""
    rapport = RapportDigest()
    if not config.origine_app:
        log.warning("digest ignoré : ORIGINE_APP n'est pas défini")
        rapport.ignore = True
        return rapport
    quand = (maintenant or datetime.now(UTC), force)
    with verrou(conn, LOCK_DIFFUSION) as obtenu:
        if not obtenu:
            rapport.ignore = True
            return rapport
        for u in charger_utilisateurs(conn, user_id):
            for canal in _canaux(config, u):
                _un_canal(conn, config, u, canal, quand, moyens or Moyens(), rapport)
    log.info("digest : %s", rapport)
    return rapport


def apercu(
    conn: psycopg.Connection,
    config: Config,
    user_id: int,
    sortie: Path,
    maintenant: datetime | None = None,
) -> Digest | None:
    """Écrit le HTML du digest dans `sortie` au lieu de l'envoyer ; rien n'est journalisé."""
    ech = _echeance(conn, config, user_id, "mail", maintenant or datetime.now(UTC))
    selection: Selection = selectionner(conn, config, user_id, ech.depuis)
    if not selection.sujets:
        return None
    contenu = construire(config.origine_app or "http://localhost:3010", ech.jour, selection)
    sortie.write_text(contenu.html, encoding="utf-8")
    return contenu
