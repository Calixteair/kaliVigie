"""Connecteur CISA KEV : catalogue JSON officiel des vulnérabilités exploitées."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import httpx

from kalivigie_worker.articles import ArticleIn
from kalivigie_worker.connectors.base import (
    ELEMENT_FAUTIF,
    MARGE,
    ConnecteurIndisponible,
    Echeance,
    Etat,
    InfoKev,
    Rejets,
    Resultat,
    date_utc,
    debut_fenetre,
    lire_borne,
    verifier_article,
)
from kalivigie_worker.packs import SourceDef

NVD = "https://nvd.nist.gov/vuln/detail/"
_RANSOM = {"Known": "oui", "Unknown": "inconnu"}


def _titre(v: dict[str, Any]) -> str:
    return f"{v['cveID']} : {v.get('vendorProject', '')} {v.get('product', '')}, " + str(
        v.get("vulnerabilityName", "")
    ).replace("—", ":")


def _contenu(v: dict[str, Any]) -> str:
    rancon = _RANSOM.get(str(v.get("knownRansomwareCampaignUse")), "inconnu")
    return (
        f"{v.get('shortDescription', '')}\n\n"
        f"Action requise : {v.get('requiredAction', '')}\n"
        f"Échéance : {v.get('dueDate', 'non précisée')}\n"
        f"Utilisée par des rançongiciels : {rancon}\n"
        f"Ajoutée au catalogue KEV le {v['dateAdded']}."
    )


def _article(v: dict[str, Any], ajout: datetime) -> ArticleIn:
    return verifier_article(
        ArticleIn(
            source_id=0,
            url=NVD + v["cveID"],
            titre=_titre(v).replace("  ", " "),
            contenu=_contenu(v),
            publie_le=ajout,
            langue="en",
            html=False,
        )
    )


def _info(v: dict[str, Any]) -> InfoKev:
    return InfoKev(str(v["cveID"]).upper(), v.get("knownRansomwareCampaignUse") == "Known")


def _entrees(
    vulns: list[Any], seuil: datetime, rejets: Rejets
) -> tuple[list[ArticleIn], list[InfoKev]]:
    """Un article par ajout de la fenêtre de collecte, mais une `InfoKev` pour **toute** entrée
    valide du catalogue : `kev` ne dépend pas de l'âge de l'ajout."""
    articles, infos = [], []
    for v in vulns:
        try:
            if not isinstance(v, dict):
                raise TypeError("entrée qui n'est pas un objet")
            ajout = date_utc(v["dateAdded"])
            info = _info(v)
            if ajout.date() >= seuil.date():
                articles.append(_article(v, ajout))
            infos.append(info)
        except ELEMENT_FAUTIF as e:
            rejets.signaler(v.get("cveID") if isinstance(v, dict) else v, e)
    return articles, infos


def fetch(source: SourceDef, etat: Etat, client: httpx.Client, echeance: Echeance) -> Resultat:
    try:
        vulns = json.loads(lire_borne(client, source.url, echeance)).get("vulnerabilities")
    except (ValueError, AttributeError) as e:
        raise ConnecteurIndisponible(f"KEV : JSON illisible ({e})") from e
    if not isinstance(vulns, list):
        raise ConnecteurIndisponible("KEV : champ « vulnerabilities » absent")
    rejets = Rejets("CISA KEV")
    seuil = debut_fenetre(etat.depuis) - MARGE
    articles, infos = _entrees(vulns, seuil, rejets)
    return Resultat(articles, kev=infos, ignores=rejets.compte)
