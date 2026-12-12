"""Envoi par canal et journal des envois (`notifications`), communs au digest et aux alertes."""

from __future__ import annotations

import smtplib
from dataclasses import dataclass
from datetime import datetime

import httpx
import psycopg

from ..config import Config
from .gabarits import Digest
from .mail import FabriqueSmtp, envoyer, mail_configure
from .ntfy import EnvoiEchec, ntfy_configure, publier
from .selection import Utilisateur

__all__ = ["LOCK_DIFFUSION", "EnvoiEchec", "Moyens", "enregistrer", "expedier"]

LOCK_DIFFUSION = 0x4B565F44  # « KV_D » : un seul processus envoie à la fois (pas de double envoi)


@dataclass(frozen=True)
class Moyens:
    """Clients réseau ; les tests y glissent un faux SMTP et un transport HTTP simulé."""

    smtp: FabriqueSmtp = smtplib.SMTP
    http: httpx.Client | None = None


def canal_ntfy(config: Config, u: Utilisateur) -> bool:
    return bool(u.ntfy_topic) and ntfy_configure(config)


def canal_mail(config: Config, u: Utilisateur) -> bool:
    return bool(u.email) and mail_configure(config)


def expedier(
    config: Config,
    u: Utilisateur,
    canal: str,
    contenu: Digest,
    *,
    clic: str,
    priorite: int,
    moyens: Moyens,
) -> None:
    """Envoie sur `mail` ou `ntfy` ; lève `EnvoiEchec` (sans donnée personnelle) en cas d'échec."""
    if canal == "ntfy" and u.ntfy_topic:
        publier(
            config,
            u.ntfy_topic,
            titre=contenu.ntfy_titre,
            message=contenu.ntfy_message,
            clic=clic,
            priorite=priorite,
            client=moyens.http,
        )
    elif canal == "mail" and u.email:
        envoyer(config, u.email, contenu.sujet, contenu.texte, contenu.html, smtp=moyens.smtp)
    else:
        raise EnvoiEchec("canal indisponible")


def enregistrer(
    conn: psycopg.Connection,
    quand: datetime,
    cible: tuple[int, int | None],
    canal: str,
    type_: str,
) -> None:
    """Journalise un envoi réussi à `quand`. `cible` : (utilisateur, sujet ou None).

    Un urgent déjà noté (index unique partiel) est ignoré.
    """
    conn.execute(
        "insert into notifications (user_id, sujet_id, canal, type, envoye_le)"
        " values (%s, %s, %s::canal_notification, %s::type_notification, %s)"
        " on conflict do nothing",
        (*cible, canal, type_, quand),
    )
