"""Connecteur JORF : archives quotidiennes open data de la DILA, filtrées par mots-clés.

Sans compte ni clé (l'API Légifrance PISTE, elle, exige un compte OAuth : non utilisée).
Seuls les titres (TITREFULL) sont filtrés : le corps des textes est dans d'autres fichiers.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from kalivigie_worker.articles import ArticleIn
from kalivigie_worker.connectors import archive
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
    parametre_liste,
    parse_xml_sur,
    verifier_article,
)
from kalivigie_worker.packs import SourceDef

log = logging.getLogger(__name__)

BASE = "https://echanges.dila.gouv.fr/OPENDATA/JORF/"
LEGIFRANCE = "https://www.legifrance.gouv.fr/jorf/id/"
MOTS_DEFAUT = [
    "économie numérique", "transition numérique", "souveraineté numérique",
    "ministre du numérique", "cybersécurité", "cyberattaque", "système d'information",
    "systèmes d'information",
    "données à caractère personnel", "protection des données", "intelligence artificielle",
    "communications électroniques", "télécommunications", "réseaux et services",
    "sécurité des réseaux", "ANSSI", "CNIL", "Arcep", "cryptologie", "opérateur de communications",
]  # fmt: skip
MAX_ARCHIVES = 45
MEMOIRE = timedelta(days=10)  # archives déjà traitées conservées dans l'état (borne la liste)
_ARCHIVE = re.compile(r'href="(JORF_(\d{8})-(\d{6})\.tar\.gz)"')
_TEXTE = re.compile(r"(?:^|/)texte/version/JORF/TEXT/(?:\d{2}/){5}JORFTEXT\d{12}\.xml$")


@dataclass(frozen=True)
class Filtre:
    mots: list[str]
    natures: list[str]  # vide : toutes les natures

    def accepte(self, titre: str, nature: str) -> bool:
        if self.natures and nature.upper() not in self.natures:
            return False
        return any(m in titre.lower() for m in self.mots)


def _date_archive(nom: str) -> datetime:
    return datetime.strptime(nom[5:20], "%Y%m%d-%H%M%S").replace(tzinfo=UTC)


def archives_depuis(
    index_html: str, depuis: datetime, deja: frozenset[str] | set[str] = frozenset()
) -> list[str]:
    """Archives incrémentales du jour de `depuis` (inclus) et après, non traitées, en ordre.

    La DILA en publie deux par jour (vers 0 h 30 et 21 h 30).
    """
    seuil = depuis.strftime("%Y%m%d") + "-000000"
    noms = [(f"{d}-{h}", n) for n, d, h in _ARCHIVE.findall(index_html)]
    return [n for horodatage, n in sorted(noms) if horodatage >= seuil and n not in deja]


def _texte_xml(racine: Any, chemin: str) -> str:
    return (racine.findtext(chemin) or "").strip()


def _article(donnees: bytes, filtre: Filtre, depuis: date) -> ArticleIn | None:
    racine = parse_xml_sur(donnees)
    ident = _texte_xml(racine, "META/META_COMMUN/ID")
    titre = _texte_xml(racine, "META/META_SPEC/META_TEXTE_VERSION/TITREFULL")
    nature = _texte_xml(racine, "META/META_COMMUN/NATURE")
    if not ident or not titre or not filtre.accepte(titre, nature):
        return None
    chronique = "META/META_SPEC/META_TEXTE_CHRONICLE/"
    publi = _texte_xml(racine, chronique + "DATE_PUBLI")
    if not publi or date.fromisoformat(publi) < depuis:
        return None  # nouvelle version consolidée d'un texte ancien, pas une parution
    lignes = [
        titre,
        "",
        f"Nature : {nature.lower()}",
        f"Ministère : {_texte_xml(racine, 'META/META_SPEC/META_TEXTE_VERSION/MINISTERE')}",
        f"NOR : {_texte_xml(racine, chronique + 'NOR')}",
        _texte_xml(racine, chronique + "ORIGINE_PUBLI"),
    ]
    return verifier_article(
        ArticleIn(
            source_id=0,
            url=LEGIFRANCE + ident,
            titre=titre,
            contenu="\n".join(lignes),
            publie_le=date_utc(publi),
            langue="fr",
            html=False,
        )
    )


def articles_archive(
    contenu: bytes, filtre: Filtre, depuis: date, rejets: Rejets
) -> list[ArticleIn]:
    """Lit une archive en mémoire ; un texte fautif est ignoré, archive corrompue : arrêt."""
    resultat = []
    try:
        for nom, donnees in archive.membres(contenu, _TEXTE.search):
            try:
                article = _article(donnees, filtre, depuis)
            except ELEMENT_FAUTIF as e:
                rejets.signaler(nom, e)
            else:
                if article:
                    resultat.append(article)
    except archive.ArchiveInvalide as e:
        rejets.signaler("archive", e)
    return resultat


def _telecharger(
    nouvelles: list[str], client: httpx.Client, echeance: Echeance, filtre: Filtre,
    seuil: date, rejets: Rejets,
) -> tuple[dict[str, ArticleIn], list[str]]:  # fmt: skip
    """Télécharge les archives dans l'ordre ; arrêt au premier échec réseau."""
    articles: dict[str, ArticleIn] = {}
    faites: list[str] = []
    for nom in nouvelles:
        try:
            contenu = lire_borne(client, BASE + nom, echeance)
        except httpx.HTTPStatusError as e:
            if e.response.is_server_error:
                if not faites:
                    raise
                break
            rejets.signaler(nom, e)  # 4xx : archive introuvable, inutile de bloquer les suivantes
        except (httpx.HTTPError, ConnecteurIndisponible) as e:
            if not faites:
                raise
            log.warning("JORF : arrêt avant %s (%s), reprise au prochain passage", nom, e)
            break
        else:
            for a in articles_archive(contenu, filtre, seuil, rejets):
                articles[a.url] = a  # un texte peut figurer en plusieurs versions
        faites.append(nom)
    return articles, faites


def fetch(source: SourceDef, etat: Etat, client: httpx.Client, echeance: Echeance) -> Resultat:
    filtre = Filtre(
        [m.lower() for m in parametre_liste(source, "mots_cles", MOTS_DEFAUT)],
        [n.upper() for n in parametre_liste(source, "natures", [])],
    )
    debut = debut_fenetre(etat.depuis)
    index = lire_borne(client, BASE, echeance).decode("utf-8", "replace")
    memoire = etat.memoire.get("archives")
    traitees = {n for n in memoire if isinstance(n, str)} if isinstance(memoire, list) else set()
    nouvelles = archives_depuis(index, debut - MARGE, traitees)[:MAX_ARCHIVES]
    rejets = Rejets("JORF")
    articles, faites = _telecharger(
        nouvelles, client, echeance, filtre, (debut - MARGE).date(), rejets
    )
    if not faites:
        return Resultat([], debut, {"archives": sorted(traitees)})
    derniere = _date_archive(faites[-1])
    garde = [n for n in sorted(traitees | set(faites)) if _date_archive(n) >= derniere - MEMOIRE]
    return Resultat(list(articles.values()), derniere, {"archives": garde}, rejets.compte)
