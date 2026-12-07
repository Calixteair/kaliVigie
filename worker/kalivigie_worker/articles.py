"""Insertion d'un article : URL canonisée, empreinte, statut selon les doublons."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import psycopg

from kalivigie_worker.canon import canonical_url, empreinte, html_to_text

Resultat = Literal["insere", "doublon_url", "ecarte"]
TITRE_MAX = 80

_INSERT = """
insert into articles
  (source_id, miniflux_entry_id, url, url_origine, titre, contenu, langue, publie_le, empreinte,
   statut)
values (
  %(source_id)s, %(entry_id)s, %(url)s, %(url_origine)s, %(titre)s, %(contenu)s, %(langue)s,
  %(publie_le)s, %(empreinte)s,
  case when exists (select 1 from articles where empreinte = %(empreinte)s)
       then 'ecarte'::statut_article else 'nouveau'::statut_article end
)
on conflict (url) do nothing
returning statut
"""


@dataclass
class ArticleIn:
    source_id: int
    url: str
    titre: str
    contenu: str
    publie_le: datetime | None
    miniflux_entry_id: int | None = None
    langue: str | None = None
    html: bool = True


def _titre(titre: str, texte: str, url: str) -> str:
    return titre.strip() or texte[:TITRE_MAX].replace("\n", " ").strip() or url


def insert_article(conn: psycopg.Connection, a: ArticleIn) -> Resultat:
    """Insère l'article ; `doublon_url` si l'URL (ou l'entrée Miniflux) est déjà connue."""
    url = canonical_url(a.url)
    texte = html_to_text(a.contenu) if a.html else a.contenu.strip()
    titre = _titre(a.titre, texte, url)
    params = {
        "source_id": a.source_id,
        "entry_id": a.miniflux_entry_id,
        "url": url,
        "url_origine": a.url.strip(),
        "titre": titre,
        "contenu": texte,
        "langue": a.langue,
        "publie_le": a.publie_le,
        "empreinte": empreinte(titre, texte, url),
    }
    try:
        with (
            conn.transaction()
        ):  # point de sauvegarde : le conflit d'entrée ne casse pas l'appelant
            row = conn.execute(_INSERT, params).fetchone()
    except psycopg.errors.UniqueViolation:  # (source_id, miniflux_entry_id) déjà présent
        return "doublon_url"
    if row is None:
        return "doublon_url"
    return "ecarte" if row[0] == "ecarte" else "insere"
