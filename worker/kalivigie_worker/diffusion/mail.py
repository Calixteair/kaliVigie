"""Envoi de mails en SMTP (submission 587, STARTTLS), délais bornés, aucune donnée loguée."""

from __future__ import annotations

import logging
import re
import smtplib
import ssl
from collections.abc import Callable
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Any

from ..config import Config
from .ntfy import EnvoiEchec

__all__ = ["EnvoiEchec", "envoyer", "mail_configure"]

log = logging.getLogger(__name__)

TIMEOUT_S = 20.0
PORT_DEFAUT = 587
ADRESSE = re.compile(r"[^@\s<>,;\"']+@[^@\s<>,;\"']+\.[^@\s<>,;\"']+")

FabriqueSmtp = Callable[..., Any]  # smtplib.SMTP ou une doublure de test


def mail_configure(config: Config) -> bool:
    return bool(config.smtp_host and config.mail_from)


def _message(config: Config, destinataire: str, sujet: str, texte: str, html: str) -> EmailMessage:
    """Message multipart (texte puis HTML) avec `List-Unsubscribe` vers les réglages."""
    msg = EmailMessage()
    msg["From"] = config.mail_from
    msg["To"] = destinataire
    msg["Subject"] = sujet
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain="kalivigie.invalid")
    msg["Auto-Submitted"] = "auto-generated"
    if config.origine_app:
        msg["List-Unsubscribe"] = f"<{config.origine_app}/reglages>"
    msg.set_content(texte)
    msg.add_alternative(html, subtype="html")
    return msg


def envoyer(
    config: Config,
    destinataire: str,
    sujet: str,
    texte: str,
    html: str,
    *,
    smtp: FabriqueSmtp = smtplib.SMTP,
) -> None:
    """Envoie un mail ; lève `EnvoiEchec` sans rien révéler de l'adresse ni du contenu."""
    if not mail_configure(config) or not ADRESSE.fullmatch(destinataire):
        raise EnvoiEchec("mail non configuré ou destinataire invalide")
    try:
        msg = _message(config, destinataire, sujet, texte, html)
        with smtp(config.smtp_host, config.smtp_port or PORT_DEFAUT, timeout=TIMEOUT_S) as s:
            s.starttls(context=ssl.create_default_context())
            if config.smtp_user and config.smtp_password:
                s.login(config.smtp_user, config.smtp_password)
            s.send_message(msg)
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        log.warning("mail : envoi en échec (%s)", type(exc).__name__)
        raise EnvoiEchec("smtp indisponible") from None
