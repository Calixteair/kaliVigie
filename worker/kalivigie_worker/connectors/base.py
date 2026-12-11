"""Socle des connecteurs : protocole, limites et utilitaires communs."""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

import httpx
from defusedxml.ElementTree import ParseError
from defusedxml.ElementTree import fromstring as _fromstring

from kalivigie_worker.articles import ArticleIn
from kalivigie_worker.packs import SourceDef

log = logging.getLogger(__name__)

USER_AGENT = "kaliVigie/0.1"
PREMIER_PASSAGE = timedelta(days=30)
# Recul des fenêtres basées sur une date : un ajout tardif (fuseau, mise en ligne différée) reste
# vu ; la déduplication d'URL absorbe le chevauchement.
MARGE = timedelta(days=3)
TIMEOUT = 30.0  # par lecture réseau ; l'échéance totale est portée par `Echeance`
ECHEANCE_DEFAUT = 300.0
MAX_OCTETS_REPONSE = 20_000_000

# Erreurs d'un seul élément (entrée mal formée, date illisible, XML invalide, NUL...) : l'élément
# est ignoré et compté, la source continue. `defusedxml` lève des sous-classes de ValueError.
ELEMENT_FAUTIF = (ValueError, KeyError, TypeError, ParseError)


class ConnecteurIndisponible(RuntimeError):
    """La source amont ne peut pas être lue (API retirée, format inattendu, trop volumineux)."""


class EcheanceDepassee(ConnecteurIndisponible):
    """Le temps total alloué à la source est écoulé."""


class Echeance:
    """Échéance totale d'une source : les délais httpx ne bornent que chaque lecture."""

    def __init__(self, duree: float = ECHEANCE_DEFAUT) -> None:
        self._fin = time.monotonic() + duree

    def restant(self) -> float:
        reste = self._fin - time.monotonic()
        if reste <= 0:
            raise EcheanceDepassee("échéance totale de la source dépassée")
        return reste


@dataclass
class Etat:
    """État persistant d'une source : curseur de date et mémoire propre au connecteur."""

    depuis: datetime | None = None
    memoire: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InfoKev:
    """Une CVE du catalogue KEV (exploitation active) ; écrite dans `cve_infos` par le runner."""

    cve: str
    rancongiciel: bool


@dataclass
class Resultat:
    """Sortie d'un connecteur. `depuis` None : le runner avance l'état à l'heure de début."""

    articles: list[ArticleIn]
    depuis: datetime | None = None
    memoire: dict[str, Any] = field(default_factory=dict)
    ignores: int = 0
    kev: list[InfoKev] = field(default_factory=list)


class Connecteur(Protocol):
    """Collecte une source ; `source_id` vaut 0 dans les articles, le runner le remplace."""

    def __call__(
        self, source: SourceDef, etat: Etat, client: httpx.Client, echeance: Echeance
    ) -> Resultat: ...


@dataclass
class Rejets:
    """Compte et journalise les éléments ignorés d'une source."""

    nom: str
    compte: int = 0

    def signaler(self, reference: object, erreur: Exception) -> None:
        self.compte += 1
        log.warning("%s : élément ignoré (%.80r) : %s", self.nom, reference, erreur)


def maintenant() -> datetime:
    return datetime.now(UTC)


def debut_fenetre(depuis: datetime | None) -> datetime:
    """Borne basse de la collecte : `depuis`, ou 30 jours en arrière au premier passage."""
    if depuis is None:
        return maintenant() - PREMIER_PASSAGE
    return depuis if depuis.tzinfo else depuis.replace(tzinfo=UTC)


def date_utc(texte: str) -> datetime:
    """Minuit UTC d'une date ISO (`2026-12-04`, suivie ou non d'une heure ou d'un fuseau)."""
    return datetime.combine(date.fromisoformat(texte[:10]), datetime.min.time(), UTC)


def verifier_article(article: ArticleIn) -> ArticleIn:
    """Refuse un article que Postgres rejetterait (caractère NUL)."""
    if any("\x00" in t for t in (article.url, article.titre, article.contenu)):
        raise ValueError("caractère NUL dans l'article")
    return article


def parse_xml_sur(data: bytes) -> Any:
    """Parse du XML externe avec defusedxml : DTD et entités refusées, quel que soit l'encodage."""
    return _fromstring(data, forbid_dtd=True)


def parametre_liste(source: SourceDef, cle: str, defaut: list[str]) -> list[str]:
    """Lit un paramètre de source : liste de textes non vides (les entiers YAML sont acceptés)."""
    valeur = source.parametres.get(cle, defaut)
    if not isinstance(valeur, list) or not all(
        isinstance(v, str | int) and not isinstance(v, bool) and str(v) for v in valeur
    ):
        raise ValueError(f"{source.nom} : parametres.{cle} doit être une liste de textes")
    return [str(v) for v in valeur]


def echeance_pour(source: SourceDef) -> Echeance:
    """Échéance de la source : `parametres.echeance_secondes` (défaut 300 s)."""
    duree = source.parametres.get("echeance_secondes", ECHEANCE_DEFAUT)
    if isinstance(duree, bool) or not isinstance(duree, int | float) or duree <= 0:
        raise ValueError(f"{source.nom} : parametres.echeance_secondes doit être un nombre > 0")
    return Echeance(float(duree))


def lire_borne(
    client: httpx.Client,
    url: str,
    echeance: Echeance,
    *,
    donnees: Mapping[str, str] | None = None,
    headers: Mapping[str, str] | None = None,
    delai: float = TIMEOUT,
    limite: int = MAX_OCTETS_REPONSE,
) -> bytes:
    """GET (ou POST si `donnees`) lu par blocs : taille et durée totales bornées."""
    with client.stream(
        "POST" if donnees else "GET",
        url,
        data=donnees,
        headers=headers,
        timeout=min(delai, echeance.restant()),
    ) as reponse:
        reponse.raise_for_status()
        annonce = reponse.headers.get("content-length", "")
        if annonce.isdigit() and int(annonce) > limite:
            raise ConnecteurIndisponible(f"réponse trop volumineuse : {url}")
        tampon = bytearray()
        for bloc in reponse.iter_bytes():
            echeance.restant()
            tampon += bloc
            if len(tampon) > limite:
                raise ConnecteurIndisponible(f"réponse trop volumineuse : {url}")
    return bytes(tampon)
