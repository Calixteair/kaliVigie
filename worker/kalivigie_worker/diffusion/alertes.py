"""Alertes immédiates : les sujets devenus urgents et visibles partent en un envoi groupé par
utilisateur, en ntfy (sinon en mail).

Appelées après chaque passage `intelligence`. Un envoi réunit tous les urgents en attente (au plus
`limite` de `urgents_a_signaler`, le reste attend) et ne part qu'une heure (`INTERVALLE_ALERTES`)
après le précédent : entre-temps les urgents s'accumulent. Une ligne `notifications` par sujet,
toutes à la même date, n'est écrite qu'après un envoi réussi ; une alerte ne part qu'une fois par
utilisateur et par sujet (index unique partiel, contrôlé avant l'envoi et à l'écriture).
Au premier passage d'un utilisateur, puis à chaque passage où ses alertes sont coupées (préférence
ou aucun canal), les urgents visibles sont marqués notifiés sans être envoyés : réactiver les
alertes n'envoie que ce qui arrive ensuite.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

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
from .gabarits import construire_alertes
from .selection import (
    VISIBLES,
    SujetRetenu,
    Utilisateur,
    charger_utilisateurs,
    parametres,
    urgents_a_signaler,
)
from .textes import lien_sujet

__all__ = ["RapportAlertes", "alerter"]

log = logging.getLogger(__name__)

INTERVALLE_ALERTES = timedelta(hours=1)  # délai minimal entre deux envois au même utilisateur

_AMORCER = "\n".join(
    (
        VISIBLES,
        """insert into notifications (user_id, sujet_id, canal, type, envoye_le)
select %(uid)s, vis.id, %(canal)s::canal_notification, 'urgent', %(envoye)s
from vis where vis.urgent
on conflict do nothing""",
    )
)


@dataclass
class RapportAlertes:
    sujets_envoyes: int = 0  # sujets signalés (un envoi groupé en compte plusieurs)
    amorcees: int = 0  # urgents marqués notifiés sans envoi (premier passage, alertes coupées)
    erreurs: int = 0
    ignore: bool = False


def _canal(config: Config, u: Utilisateur) -> str | None:
    """ntfy si l'utilisateur a un topic, sinon un mail court ; None si rien n'est possible."""
    if canal_ntfy(config, u):
        return "ntfy"
    return "mail" if canal_mail(config, u) else None


def intervalle_ecoule(dernier: datetime | None, quand: datetime) -> bool:
    """Un envoi est permis : aucun précédent, ou au moins `INTERVALLE_ALERTES` depuis."""
    return dernier is None or quand - dernier >= INTERVALLE_ALERTES


def _dernier_envoi(conn: psycopg.Connection, user_id: int) -> datetime | None:
    row = conn.execute(
        "select max(envoye_le) from notifications where user_id = %s and type = 'urgent'",
        (user_id,),
    ).fetchone()
    return row[0] if row else None


def _amorcer(conn: psycopg.Connection, config: Config, u: Utilisateur, quand: datetime) -> int:
    """Marque les urgents visibles comme notifiés, sans rien envoyer.

    Datés d'un intervalle avant `quand` : un amorçage n'est pas un envoi et ne retarde pas la
    première vraie alerte.
    """
    canal = "ntfy" if u.ntfy_topic else "mail"
    envoye = quand - INTERVALLE_ALERTES
    with conn.transaction():
        n = conn.execute(_AMORCER, parametres(config, u.id, canal=canal, envoye=envoye)).rowcount
        conn.execute(
            "update users set alertes_amorcees_le = now() where id = %s"
            " and alertes_amorcees_le is null",
            (u.id,),
        )
    return max(n, 0)


def _amorcee(conn: psycopg.Connection, user_id: int) -> bool:
    row = conn.execute(
        "select alertes_amorcees_le is not null from users where id = %s", (user_id,)
    )
    return bool((one := row.fetchone()) and one[0])


def _a_signaler(
    conn: psycopg.Connection,
    config: Config,
    u: Utilisateur,
    quand: datetime,
    rapport: RapportAlertes,
) -> tuple[str, list[SujetRetenu]] | None:
    """(canal, sujets) à envoyer maintenant, ou None : amorçage, alertes coupées, intervalle."""
    canal = _canal(config, u)
    if not _amorcee(conn, u.id) or not u.alertes_urgentes or canal is None:
        rapport.amorcees += _amorcer(conn, config, u, quand)
        return None
    if not intervalle_ecoule(_dernier_envoi(conn, u.id), quand):
        return None  # les urgents s'accumulent jusqu'à l'envoi suivant
    sujets = urgents_a_signaler(conn, config, u.id, quand)
    return (canal, sujets) if sujets else None


def _envoyer(
    config: Config,
    u: Utilisateur,
    canal: str,
    sujets: list[SujetRetenu],
    quand: datetime,
    moyens: Moyens,
) -> None:
    contenu = construire_alertes(config.origine_app or "", quand.date(), sujets)
    clic = lien_sujet(config.origine_app or "", sujets[0].id) if len(sujets) == 1 else None
    expedier(
        config,
        u,
        canal,
        contenu,
        clic=clic or f"{config.origine_app}/",
        priorite=4,
        moyens=moyens,
    )


def _enregistrer(
    conn: psycopg.Connection, u: Utilisateur, canal: str, sujets: list[SujetRetenu], quand: datetime
) -> None:
    try:
        with conn.transaction():
            for s in sujets:
                enregistrer(conn, quand, (u.id, s.id), canal, "urgent")
    except Exception:
        log.error(
            "alerte envoyée mais non enregistrée (utilisateur %d, %d sujet(s)) : "
            "elle sera renvoyée au passage suivant",
            u.id,
            len(sujets),
        )
        raise


def _alerter_utilisateur(
    conn: psycopg.Connection,
    config: Config,
    u: Utilisateur,
    quand: datetime,
    moyens: Moyens,
    rapport: RapportAlertes,
) -> None:
    prevu = _a_signaler(conn, config, u, quand, rapport)
    if prevu is None:
        return
    canal, sujets = prevu
    try:
        _envoyer(config, u, canal, sujets, quand, moyens)
    except EnvoiEchec:
        rapport.erreurs += 1
        log.warning("alerte : échec d'envoi (utilisateur %d, canal %s)", u.id, canal)
        return  # service en panne : rien d'enregistré, tout repart au passage suivant
    _enregistrer(conn, u, canal, sujets, quand)
    rapport.sujets_envoyes += len(sujets)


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
    if rapport.sujets_envoyes or rapport.erreurs or rapport.amorcees:
        log.info("alertes : %s", rapport)
    return rapport
