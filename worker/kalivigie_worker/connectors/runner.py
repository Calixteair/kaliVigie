"""Passage des connecteurs : état par source dans worker_state, une transaction par source."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

import httpx
import psycopg

from kalivigie_worker.articles import insert_article
from kalivigie_worker.connectors import CONNECTEURS
from kalivigie_worker.connectors.base import USER_AGENT, Etat, InfoKev, echeance_pour, maintenant
from kalivigie_worker.packs import Pack, SourceDef

log = logging.getLogger(__name__)

DELAI_ENTRE_SOURCES = 1.0


@dataclass
class RunReport:
    sources: int = 0
    inserees: int = 0
    doublons_url: int = 0
    ecartees: int = 0
    ignores: int = 0  # éléments fautifs écartés par les connecteurs, sans faire échouer la source
    erreurs: list[str] = field(default_factory=list)


def _cle(source_id: int) -> str:
    return f"connecteur:{source_id}"


def _lire_etat(conn: psycopg.Connection, source_id: int) -> Etat:
    row = conn.execute("select valeur from worker_state where cle = %s", (_cle(source_id),))
    valeur = row.fetchone()
    if not valeur:
        return Etat()
    try:
        memoire = valeur[0].get("memoire", {})
        if not isinstance(memoire, dict):
            raise TypeError("mémoire qui n'est pas un objet")
        return Etat(datetime.fromisoformat(valeur[0]["depuis"]), memoire)
    except (KeyError, TypeError, ValueError):
        log.warning("état illisible pour %s, repart du premier passage", _cle(source_id))
        return Etat()


def _ecrire_etat(
    conn: psycopg.Connection, source_id: int, depuis: datetime, memoire: dict[str, Any]
) -> None:
    conn.execute(
        "insert into worker_state (cle, valeur) values (%s, %s::jsonb) "
        "on conflict (cle) do update set valeur = excluded.valeur, maj_le = now()",
        (_cle(source_id), json.dumps({"depuis": depuis.isoformat(), "memoire": memoire})),
    )


def _ecrire_kev(conn: psycopg.Connection, infos: list[InfoKev]) -> None:
    """CVE du catalogue KEV : exploitation active et usage par des rançongiciels.

    Le catalogue entier est relu à chaque passage : une ligne n'est écrite, et `maj_le` n'avance
    (donc les sujets ne sont réévalués), que si une valeur change.
    """
    with conn.cursor() as cur:
        cur.executemany(
            "insert into cve_infos (cve, kev, rancongiciel, maj_le) values (%s, true, %s, now())"
            " on conflict (cve) do update set kev = true, rancongiciel = excluded.rancongiciel,"
            " maj_le = now()"
            " where cve_infos.kev is distinct from true"
            " or cve_infos.rancongiciel is distinct from excluded.rancongiciel",
            [(info.cve, info.rancongiciel) for info in infos],
        )


def _definitions(packs: list[Pack]) -> dict[str, SourceDef]:
    return {s.url: s for p in packs for s in p.sources if s.connecteur}


def _sources_actives(conn: psycopg.Connection) -> list[tuple[int, str, str, str]]:
    return conn.execute(
        "select id, url, nom, connecteur from sources "
        "where type = 'connecteur' and actif order by id"
    ).fetchall()


def _traiter(
    conn: psycopg.Connection, source_id: int, definition: SourceDef, client: httpx.Client
) -> dict[str, int]:
    """Collecte une source ; articles et état sont écrits dans la même transaction."""
    debut = maintenant()
    echeance = echeance_pour(definition)
    resultat = CONNECTEURS[definition.connecteur or ""](
        definition, _lire_etat(conn, source_id), client, echeance
    )
    compte = {"insere": 0, "doublon_url": 0, "ecarte": 0, "ignore": resultat.ignores}
    with conn.transaction():
        for article in resultat.articles:
            compte[insert_article(conn, replace(article, source_id=source_id))] += 1
        _ecrire_kev(conn, resultat.kev)
        _ecrire_etat(conn, source_id, resultat.depuis or debut, resultat.memoire)
    return compte


def _client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True)


def run_connectors(
    conn: psycopg.Connection, packs: list[Pack], client: httpx.Client | None = None
) -> RunReport:
    """Exécute chaque connecteur actif ; l'échec de l'un n'arrête pas les autres."""
    report = RunReport()
    definitions = _definitions(packs)
    propre = client is None
    http = client or _client()
    try:
        for i, (source_id, url, nom, connecteur) in enumerate(_sources_actives(conn)):
            definition = definitions.get(url)
            if definition is None or connecteur not in CONNECTEURS:
                _erreur(report, f"{nom} : définition ou connecteur « {connecteur} » introuvable")
                continue
            if i and DELAI_ENTRE_SOURCES:
                time.sleep(DELAI_ENTRE_SOURCES)
            _une_source(conn, source_id, definition, http, report)
    finally:
        if propre:
            http.close()
    log.info("connecteurs : %s", report)
    return report


def _erreur(report: RunReport, message: str) -> None:
    log.error(message)
    report.erreurs.append(message)


def _une_source(
    conn: psycopg.Connection,
    source_id: int,
    definition: SourceDef,
    client: httpx.Client,
    report: RunReport,
) -> None:
    try:
        compte: dict[str, Any] = _traiter(conn, source_id, definition, client)
    except Exception as e:  # noqa: BLE001 - une source en échec ne doit pas arrêter les autres
        _erreur(report, f"{definition.nom} : {type(e).__name__}: {e}")
        return
    report.sources += 1
    report.inserees += compte["insere"]
    report.doublons_url += compte["doublon_url"]
    report.ecartees += compte["ecarte"]
    report.ignores += compte["ignore"]
