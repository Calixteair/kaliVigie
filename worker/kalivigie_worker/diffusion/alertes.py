"""Alertes immédiates : un sujet qui devient urgent et visible déclenche un ntfy (sinon un mail).

Appelées après chaque passage `intelligence`. Une alerte ne part qu'une fois par utilisateur et
par sujet (index unique partiel de `notifications`, contrôlé avant l'envoi et à l'écriture).
Au premier passage d'un utilisateur, les urgents déjà présents sont marqués notifiés sans être
envoyés : pas de rattrapage massif au déploiement.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import psycopg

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
from .gabarits import construire_alerte
from .selection import (
    VISIBLES,
    Utilisateur,
    charger_utilisateurs,
    parametres,
    urgents_a_signaler,
)

__all__ = ["RapportAlertes", "alerter"]

log = logging.getLogger(__name__)

_AMORCER = "\n".join(
    (
        VISIBLES,
        """insert into notifications (user_id, sujet_id, canal, type)
select %(uid)s, vis.id, %(canal)s::canal_notification, 'urgent' from vis where vis.urgent
on conflict do nothing""",
    )
)


@dataclass
class RapportAlertes:
    envoyees: int = 0
    amorcees: int = 0  # urgents antérieurs marqués notifiés sans envoi
    erreurs: int = 0
    ignore: bool = False


def _canal(config: Config, u: Utilisateur) -> str | None:
    """ntfy si l'utilisateur a un topic, sinon un mail court ; None si rien n'est possible."""
    if canal_ntfy(config, u):
        return "ntfy"
    return "mail" if canal_mail(config, u) else None


def _amorcer(conn: psycopg.Connection, config: Config, u: Utilisateur) -> int:
    """Première passe : marque les urgents visibles comme notifiés, sans rien envoyer."""
    canal = "ntfy" if u.ntfy_topic else "mail"
    with conn.transaction():
        n = conn.execute(_AMORCER, parametres(config, u.id, canal=canal)).rowcount
        conn.execute("update users set alertes_amorcees_le = now() where id = %s", (u.id,))
    return max(n, 0)


def _amorcee(conn: psycopg.Connection, user_id: int) -> bool:
    row = conn.execute(
        "select alertes_amorcees_le is not null from users where id = %s", (user_id,)
    )
    return bool((one := row.fetchone()) and one[0])


def _alerter_utilisateur(
    conn: psycopg.Connection,
    config: Config,
    u: Utilisateur,
    quand: datetime,
    moyens: Moyens,
    rapport: RapportAlertes,
) -> None:
    if not _amorcee(conn, u.id):
        rapport.amorcees += _amorcer(conn, config, u)
        return
    canal = _canal(config, u)
    if not u.alertes_urgentes or canal is None:
        return
    for s in urgents_a_signaler(conn, config, u.id, quand):
        contenu = construire_alerte(config.origine_app or "", quand.date(), s)
        try:
            expedier(
                config,
                u,
                canal,
                contenu,
                clic=f"{config.origine_app}/?s={s.id}",
                priorite=4,
                moyens=moyens,
            )
        except EnvoiEchec:
            rapport.erreurs += 1
            log.warning("alerte : échec d'envoi (utilisateur %d, canal %s)", u.id, canal)
            return  # service en panne : inutile d'insister, réessai au passage suivant
        enregistrer(conn, quand, (u.id, s.id), canal, "urgent")
        rapport.envoyees += 1


def alerter(
    conn: psycopg.Connection,
    config: Config,
    moyens: Moyens | None = None,
    *,
    maintenant: datetime | None = None,
) -> RapportAlertes:
    """Envoie les alertes des sujets devenus urgents depuis le dernier passage."""
    rapport = RapportAlertes()
    if not config.origine_app:
        log.warning("alertes ignorées : ORIGINE_APP n'est pas défini")
        rapport.ignore = True
        return rapport
    quand = maintenant or datetime.now(UTC)
    with verrou(conn, LOCK_DIFFUSION) as obtenu:
        if not obtenu:
            rapport.ignore = True
            return rapport
        for u in charger_utilisateurs(conn):
            _alerter_utilisateur(conn, config, u, quand, moyens or Moyens(), rapport)
    if rapport.envoyees or rapport.erreurs or rapport.amorcees:
        log.info("alertes : %s", rapport)
    return rapport
