"""Connecteur EUR-Lex : requête SPARQL publique sur Cellar (Office des publications), par EuroVoc.

Sans compte ni clé. Le filtrage se fait côté serveur sur les concepts EuroVoc.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from kalivigie_worker.articles import ArticleIn
from kalivigie_worker.connectors.base import (
    ELEMENT_FAUTIF,
    TIMEOUT,
    ConnecteurIndisponible,
    Echeance,
    Etat,
    Rejets,
    Resultat,
    date_utc,
    debut_fenetre,
    lire_borne,
    parametre_liste,
    verifier_article,
)
from kalivigie_worker.packs import SourceDef

ENDPOINT = "https://publications.europa.eu/webapi/rdf/sparql"
LANGUE_URI = "http://publications.europa.eu/resource/authority/language/"
LANGUES = {"fr": "FRA", "en": "ENG"}
BASE_TEXTE = "https://eur-lex.europa.eu/legal-content"
CHEMIN_LANGUE = {"fr": "FR", "en": "EN"}
# IA, protection des données, vie privée, traitement des données, criminalité informatique,
# piratage, cryptographie, signature électronique, télécommunication, Internet
EUROVOC_DEFAUT = ["3030", "5181", "2828", "4488", "3027", "3033", "6778", "6370", "4424", "6088"]
# Recul de sécurité : la date du document précède parfois sa mise en ligne dans Cellar
RECUL = timedelta(days=7)
LIMITE = 500
_REQUETE = """\
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?celex ?date ?title WHERE {{
  ?w cdm:work_date_document ?date ;
     cdm:resource_legal_id_celex ?celex ;
     cdm:work_is_about_concept_eurovoc ?c .
  VALUES ?c {{ {concepts} }}
  ?e cdm:expression_belongs_to_work ?w ;
     cdm:expression_uses_language <{langue_uri}{lang}> ;
     cdm:expression_title ?title .
  FILTER(?date >= "{depuis}"^^xsd:date)
}} ORDER BY DESC(?date) LIMIT {limite}
"""


def _requete(concepts: list[str], depuis: datetime, langue: str) -> str:
    uris = " ".join(f"<http://eurovoc.europa.eu/{c}>" for c in concepts)
    return _REQUETE.format(
        concepts=uris,
        langue_uri=LANGUE_URI,
        lang=LANGUES[langue],
        depuis=depuis.date().isoformat(),
        limite=LIMITE,
    )


def _article(ligne: dict[str, Any], langue: str) -> ArticleIn:
    celex = ligne["celex"]["value"]
    titre = ligne["title"]["value"].replace("\u00a0", " ").replace("—", ":")
    date = ligne["date"]["value"]
    url = f"{BASE_TEXTE}/{CHEMIN_LANGUE[langue]}/TXT/?uri=CELEX:{quote(celex)}"
    return verifier_article(
        ArticleIn(
            source_id=0,
            url=url,
            titre=titre,
            contenu=f"{titre}\n\nRéférence CELEX : {celex}\nDate du document : {date}",
            publie_le=date_utc(date),
            langue=langue,
            html=False,
        )
    )


def _lignes(client: httpx.Client, requete: str, echeance: Echeance) -> list[dict[str, Any]]:
    corps = lire_borne(
        client,
        ENDPOINT,
        echeance,
        donnees={"query": requete},
        headers={"Accept": "application/sparql-results+json"},
        delai=TIMEOUT * 2,
    )
    try:
        return list(json.loads(corps)["results"]["bindings"])
    except (KeyError, TypeError, ValueError) as e:
        raise ConnecteurIndisponible(f"EUR-Lex : réponse SPARQL inattendue ({e})") from e


def fetch(source: SourceDef, etat: Etat, client: httpx.Client, echeance: Echeance) -> Resultat:
    langue = source.langue if source.langue in LANGUES else "fr"
    concepts = parametre_liste(source, "eurovoc", EUROVOC_DEFAUT)
    if not all(c.isdigit() for c in concepts):
        raise ValueError(f"{source.nom} : parametres.eurovoc ne contient que des identifiants")
    prefixes = tuple(parametre_liste(source, "celex_prefixes", ["3"]))
    debut = debut_fenetre(etat.depuis) - RECUL
    rejets = Rejets("EUR-Lex")
    articles = []
    for ligne in _lignes(client, _requete(concepts, debut, langue), echeance):
        try:
            if ligne["celex"]["value"].startswith(prefixes):
                articles.append(_article(ligne, langue))
        except ELEMENT_FAUTIF as e:
            rejets.signaler(ligne, e)
    return Resultat(articles, ignores=rejets.compte)
