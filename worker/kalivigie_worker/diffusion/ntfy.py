"""Envoi ntfy : publication JSON (titres en UTF-8), délais bornés, aucune donnée loguée."""

from __future__ import annotations

import logging
import re

import httpx

from ..config import Config

__all__ = ["EnvoiEchec", "ntfy_configure", "publier"]

log = logging.getLogger(__name__)

TIMEOUT = httpx.Timeout(10.0, connect=5.0)
TOPIC = re.compile(r"[A-Za-z0-9_-]{1,64}")
MESSAGE_MAX = 3500  # la limite de ntfy est de 4096 octets


class EnvoiEchec(Exception):
    """Envoi impossible (réseau, refus du serveur, destinataire invalide) ; message sans donnée."""


def ntfy_configure(config: Config) -> bool:
    return bool(config.ntfy_url)


def publier(
    config: Config,
    topic: str,
    *,
    titre: str,
    message: str,
    clic: str,
    priorite: int = 3,
    client: httpx.Client | None = None,
) -> None:
    """Publie un message sur le topic ; lève `EnvoiEchec` sans rien révéler du contenu."""
    if not config.ntfy_url or not TOPIC.fullmatch(topic):
        raise EnvoiEchec("ntfy non configuré ou topic invalide")
    en_tetes = {"Authorization": f"Bearer {config.ntfy_token}"} if config.ntfy_token else {}
    corps = {
        "topic": topic,
        "title": titre,
        "message": message[:MESSAGE_MAX],
        "click": clic,
        "priority": priorite,
    }
    try:
        if client is not None:
            reponse = client.post(config.ntfy_url, json=corps, headers=en_tetes, timeout=TIMEOUT)
        else:
            with httpx.Client(follow_redirects=False) as propre:
                reponse = propre.post(
                    config.ntfy_url, json=corps, headers=en_tetes, timeout=TIMEOUT
                )
        reponse.raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("ntfy : envoi en échec (%s)", type(exc).__name__)
        raise EnvoiEchec("ntfy indisponible") from None
