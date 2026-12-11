"""Connecteur Have I Been Pwned : API publique des fuites vérifiées (sans clé)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

from kalivigie_worker.articles import ArticleIn
from kalivigie_worker.canon import html_to_text
from kalivigie_worker.connectors.base import (
    ELEMENT_FAUTIF,
    MARGE,
    ConnecteurIndisponible,
    Echeance,
    Etat,
    Rejets,
    Resultat,
    date_utc,
    debut_fenetre,
    lire_borne,
    verifier_article,
)
from kalivigie_worker.packs import SourceDef

PAGE = "https://haveibeenpwned.com/Breach/"
# HIBP exige un User-Agent ; aucun renseignement personnel dedans.
HEADERS = {"User-Agent": "kaliVigie/0.1", "Accept": "application/json"}
NB_TYPES_TITRE = 3
_TYPES_FR = {
    "Email addresses": "adresses e-mail",
    "Passwords": "mots de passe",
    "Usernames": "pseudos",
    "Names": "noms",
    "Phone numbers": "numéros de téléphone",
    "Physical addresses": "adresses postales",
    "IP addresses": "adresses IP",
    "Dates of birth": "dates de naissance",
    "Genders": "genres",
    "Credit cards": "cartes bancaires",
    "Partial credit card data": "données partielles de carte bancaire",
    "Bank account numbers": "numéros de compte bancaire",
    "Social media profiles": "profils de réseaux sociaux",
    "Security questions and answers": "questions de sécurité",
    "Password hints": "indices de mot de passe",
    "Employers": "employeurs",
    "Job titles": "postes",
    "Geographic locations": "localisations",
    "Account balances": "soldes de compte",
    "Purchases": "achats",
    "Payment histories": "historiques de paiement",
    "Government issued IDs": "pièces d'identité",
    "Health insurance information": "informations d'assurance santé",
    "Browser user agent details": "user-agents",
    "Device information": "informations d'appareil",
    "Display names": "noms d'affichage",
}


def _nombre(n: int) -> str:
    """Nombre à la française : espace insécable entre les milliers."""
    return f"{n:,}".replace(",", " ")


def _types(v: dict[str, Any]) -> list[str]:
    classes = v["DataClasses"]
    if not isinstance(classes, list) or not all(isinstance(c, str) for c in classes):
        raise TypeError("DataClasses doit être une liste de textes")
    return classes


def _titre(v: dict[str, Any], types: list[str], maj: bool) -> str:
    montres = ", ".join(_TYPES_FR.get(t, t) for t in types[:NB_TYPES_TITRE])
    mise_a_jour = " (mise à jour)" if maj else ""
    return f"Fuite {v['Title']}{mise_a_jour} : {_nombre(int(v['PwnCount']))} comptes ({montres})"


def _contenu(v: dict[str, Any], types: list[str]) -> str:
    verifiee = "vérifiée" if v.get("IsVerified") is True else "non vérifiée"
    lignes = [
        html_to_text(str(v.get("Description") or "")),
        f"Données exposées : {', '.join(types)}.",
        f"Date de la fuite : {v.get('BreachDate', 'inconnue')}.",
        f"Ajoutée à Have I Been Pwned le {str(v['AddedDate'])[:10]}.",
    ]
    if v.get("Domain"):
        lignes.append(f"Domaine : {v['Domain']}.")
    lignes.append(f"Fuite {verifiee} par HIBP.")
    return "\n".join(ligne for ligne in lignes if ligne)


def _horodatage(texte: str) -> datetime:
    dt = datetime.fromisoformat(texte)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _article(v: dict[str, Any], maj: bool) -> ArticleIn:
    types = _types(v)
    url = PAGE + quote(str(v["Name"]), safe="")
    quand = _horodatage(str(v["ModifiedDate" if maj else "AddedDate"]))
    if maj:
        url += f"?maj={quand.date().isoformat()}"
    return verifier_article(
        ArticleIn(
            source_id=0,
            url=url,
            titre=_titre(v, types, maj),
            contenu=_contenu(v, types),
            publie_le=quand,
            langue="en",
            html=False,
        )
    )


def _a_garder(v: dict[str, Any]) -> bool:
    return not v.get("IsFabricated") and not v.get("IsSpamList")


def _article_de(v: dict[str, Any], seuil: datetime) -> ArticleIn | None:
    """Article d'ajout si la fuite est ajoutée dans la fenêtre ; article de mise à jour si une
    fuite plus ancienne a été révisée dans la fenêtre ; sinon rien."""
    if not _a_garder(v):
        return None
    ajout = date_utc(str(v["AddedDate"]))
    if ajout.date() >= seuil.date():
        return _article(v, maj=False)
    revision = date_utc(str(v["ModifiedDate"]))
    if revision > ajout and revision.date() >= seuil.date():
        return _article(v, maj=True)
    return None


def fetch(source: SourceDef, etat: Etat, client: httpx.Client, echeance: Echeance) -> Resultat:
    try:
        fuites = json.loads(lire_borne(client, source.url, echeance, headers=HEADERS))
    except ValueError as e:
        raise ConnecteurIndisponible(f"HIBP : JSON illisible ({e})") from e
    if not isinstance(fuites, list):
        raise ConnecteurIndisponible("HIBP : liste de fuites attendue")
    rejets = Rejets("Have I Been Pwned")
    seuil = debut_fenetre(etat.depuis) - MARGE
    articles = []
    for v in fuites:
        try:
            if not isinstance(v, dict):
                raise TypeError("entrée qui n'est pas un objet")
            if article := _article_de(v, seuil):
                articles.append(article)
        except ELEMENT_FAUTIF as e:
            rejets.signaler(v.get("Name") if isinstance(v, dict) else v, e)
    return Resultat(articles, ignores=rejets.compte)
