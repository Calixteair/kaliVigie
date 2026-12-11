"""Enrichissement des CVE par l'API publique NVD 2.0 : score CVSS de base.

On interroge `cves/2.0?cveId=...` pour les CVE des sujets actifs (KEV d'abord, puis sujets récemment
actifs) jamais lues, relues après 12 h tant que NVD ne publie pas de score, ou après 7 jours ; un
échec est mémorisé (délai croissant), dans la limite d'un plafond par passage. Un verrou consultatif
évite qu'un `cve` manuel double le débit du worker. Le score retenu est celui de
CVSS v4.0, sinon v3.1, sinon v3.0 ; une entrée `Primary` (NVD) l'emporte sur une `Secondary`. Le
débit de NVD (5 requêtes par 30 s sans clé, 50 avec `NVD_API_KEY`) est respecté par un délai entre
requêtes. Toute erreur est journalisée (sans contenu) et compte comme un échec non bloquant.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import psycopg

from .config import Config
from .connectors.base import (
    USER_AGENT,
    ConnecteurIndisponible,
    Echeance,
    EcheanceDepassee,
    lire_borne,
)
from .entites import CVE_SQL
from .sujets import verrou

__all__ = ["DELAI_AVEC_CLE", "DELAI_SANS_CLE", "RapportCve", "enrichir", "score_cvss"]

log = logging.getLogger(__name__)

URL_NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0"
PLAFOND_PAR_PASSAGE = 25
VALIDITE_JOURS = 7
SANS_SCORE_HEURES = 12  # CVE du jour que NVD n'a pas encore notée : relue plus souvent
DELAIS_ECHEC_HEURES = (1, 6, 24, 168)  # après le 1er, 2e, 3e puis 4e échec consécutif
LOCK_NVD = 0x4B565F4E  # « KV_N » : un seul enrichissement NVD à la fois (worker ou commande cve)
MAX_VECTEUR = 200
# 5 requêtes par 30 s sans clé, 50 avec : 6 s et 0,6 s d'écart, plus une marge.
DELAI_SANS_CLE = 6.5
DELAI_AVEC_CLE = 0.7
MAX_OCTETS_NVD = 5_000_000
_METRIQUES = ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30")  # du plus récent au plus ancien
_REFUS = {403, 429}  # limite de débit dépassée : inutile d'insister pendant ce passage


@dataclass
class RapportCve:
    interroges: int = 0
    avec_score: int = 0
    sans_score: int = 0  # NVD répond, sans CVSS publié (ou CVE inconnue de NVD)
    echecs: int = 0
    limite_debit: bool = False


@dataclass(frozen=True)
class InfoNvd:
    cvss: float | None = None
    vecteur: str | None = None


def _note(entree: Any) -> InfoNvd | None:
    donnees = entree.get("cvssData") if isinstance(entree, dict) else None
    if not isinstance(donnees, dict):
        return None
    score = donnees.get("baseScore")
    if isinstance(score, bool) or not isinstance(score, int | float) or not 0 <= score <= 10:
        return None
    vecteur = donnees.get("vectorString")
    if not isinstance(vecteur, str) or not vecteur.isprintable():
        vecteur = None  # un caractère non imprimable (NUL compris) ne va pas en base
    return InfoNvd(float(score), vecteur[:MAX_VECTEUR] if vecteur else None)


def score_cvss(cve: dict[str, Any]) -> InfoNvd:
    """Score de base de la CVE : v4.0, sinon v3.1, sinon v3.0 ; `Primary` avant `Secondary`."""
    metriques = cve.get("metrics")
    if not isinstance(metriques, dict):
        return InfoNvd()
    for cle in _METRIQUES:
        entrees = metriques.get(cle)
        if not isinstance(entrees, list):
            continue
        entrees = sorted(
            entrees, key=lambda e: not (isinstance(e, dict) and e.get("type") == "Primary")
        )
        if info := next((n for e in entrees if (n := _note(e))), None):
            return info
    return InfoNvd()


def _interroger(client: httpx.Client, cve: str, cle: str | None, echeance: Echeance) -> InfoNvd:
    url = f"{URL_NVD}?{urlencode({'cveId': cve})}"
    corps = lire_borne(
        client, url, echeance, headers={"apiKey": cle} if cle else None, limite=MAX_OCTETS_NVD
    )
    try:
        vulns = json.loads(corps).get("vulnerabilities")
    except (ValueError, AttributeError, RecursionError) as e:
        raise ConnecteurIndisponible("NVD : JSON illisible") from e
    if not isinstance(vulns, list):
        raise ConnecteurIndisponible("NVD : champ « vulnerabilities » absent")
    fiche = next(
        (
            v["cve"]
            for v in vulns
            if isinstance(v, dict) and isinstance(v.get("cve"), dict) and v["cve"].get("id") == cve
        ),
        None,
    )
    return score_cvss(fiche) if fiche else InfoNvd()


# CVE dont une lecture est due : jamais lue, ou échec dont le délai est écoulé, ou lecture trop
# ancienne (12 h sans score, 7 jours avec). Filtrée en SQL avant le `limit`.
_REQUETE_A_ENRICHIR = """
select e.valeur from sujet_entites e
  join sujets s on s.id = e.sujet_id and s.etat = 'actif'
  left join cve_infos i on i.cve = e.valeur
 where e.type = 'cve' and e.valeur ~ %(motif)s
   and (i.cve is null or case
        when i.nvd_echecs > 0 then
          coalesce(i.nvd_tente_le, '-infinity')
          + (%(delais)s::int[])[least(i.nvd_echecs, %(nb_delais)s)] * interval '1 hour' <= now()
        else i.nvd_le is null or i.nvd_le < now() - case
          when i.cvss is null then make_interval(hours => %(sans_score)s)
          else make_interval(days => %(jours)s) end
        end)
 group by e.valeur, i.kev
 order by coalesce(i.kev, false) desc, max(s.maj_le) desc, e.valeur
 limit %(plafond)s
"""


def cves_a_enrichir(conn: psycopg.Connection, plafond: int) -> list[str]:
    """CVE des sujets actifs dont la lecture NVD est due : KEV d'abord, puis sujets récents."""
    rows = conn.execute(
        _REQUETE_A_ENRICHIR,  # type: ignore[arg-type]
        {
            "motif": CVE_SQL,
            "delais": list(DELAIS_ECHEC_HEURES),
            "nb_delais": len(DELAIS_ECHEC_HEURES),
            "sans_score": SANS_SCORE_HEURES,
            "jours": VALIDITE_JOURS,
            "plafond": plafond,
        },
    ).fetchall()
    return [r[0] for r in rows]


def _ecrire(conn: psycopg.Connection, cve: str, info: InfoNvd) -> None:
    """Écrit la lecture ; une réponse sans score ni vecteur n'écrase jamais une valeur connue."""
    with conn.transaction():
        conn.execute(
            "insert into cve_infos (cve, cvss, vecteur, nvd_le, nvd_tente_le, maj_le)"
            " values (%(cve)s, %(cvss)s, %(vecteur)s, now(), now(),"
            "         case when %(cvss)s::real is null then null else now() end)"
            " on conflict (cve) do update set"
            " maj_le = case when cve_infos.cvss is distinct from"
            "                    coalesce(excluded.cvss, cve_infos.cvss)"
            "          then now() else cve_infos.maj_le end,"
            " cvss = coalesce(excluded.cvss, cve_infos.cvss),"
            " vecteur = coalesce(excluded.vecteur, cve_infos.vecteur),"
            " nvd_le = now(), nvd_tente_le = now(), nvd_echecs = 0",
            {"cve": cve, "cvss": info.cvss, "vecteur": info.vecteur},
        )


def _memoriser_echec(conn: psycopg.Connection, cve: str) -> None:
    """Un échec espace les essais suivants (`DELAIS_ECHEC_HEURES`) sans toucher au score connu."""
    with conn.transaction():
        conn.execute(
            "insert into cve_infos (cve, nvd_echecs, nvd_tente_le) values (%s, 1, now())"
            " on conflict (cve) do update set nvd_echecs = cve_infos.nvd_echecs + 1,"
            " nvd_tente_le = now()",
            (cve,),
        )


def _delai_suffisant(echeance: Echeance, delai: float) -> bool:
    try:
        return echeance.restant() > delai
    except EcheanceDepassee:
        return False


def enrichir(
    conn: psycopg.Connection,
    config: Config,
    plafond: int = PLAFOND_PAR_PASSAGE,
    arret: Callable[[], bool] = lambda: False,
    client: httpx.Client | None = None,
    dormir: Callable[[float], None] = time.sleep,
) -> RapportCve:
    """Lit sur NVD au plus `plafond` CVE, dans le budget `config.nvd_budget_s`.

    Un verrou consultatif évite que deux enrichissements (worker et commande `cve`) cumulent leur
    débit : le second repart sans rien lire.
    """
    rapport = RapportCve()
    with verrou(conn, LOCK_NVD) as obtenu:
        if not obtenu:
            log.info("NVD : un autre enrichissement est en cours")
            return rapport
        cves = cves_a_enrichir(conn, plafond)
        if cves:
            _lire_toutes(conn, config, cves, rapport, arret, client, dormir)
    log.info("NVD : %s", rapport)
    return rapport


def _lire_toutes(
    conn: psycopg.Connection,
    config: Config,
    cves: list[str],
    rapport: RapportCve,
    arret: Callable[[], bool],
    client: httpx.Client | None,
    dormir: Callable[[float], None],
) -> None:
    delai = DELAI_AVEC_CLE if config.nvd_api_key else DELAI_SANS_CLE
    echeance = Echeance(config.nvd_budget_s)
    http = client or httpx.Client(headers={"User-Agent": USER_AGENT})
    try:
        for i, cve in enumerate(cves):
            if arret() or (i and not _delai_suffisant(echeance, delai)):
                break
            if i:
                dormir(delai)
            if not _une_cve(conn, http, cve, config.nvd_api_key, echeance, rapport):
                break
    finally:
        if client is None:
            http.close()


def _une_cve(
    conn: psycopg.Connection,
    client: httpx.Client,
    cve: str,
    cle: str | None,
    echeance: Echeance,
    rapport: RapportCve,
) -> bool:
    """Faux si le passage doit s'arrêter (échéance, limite de débit). Une CVE fautive ne coûte
    qu'un échec mémorisé : l'erreur est isolée, jamais propagée aux suivantes."""
    rapport.interroges += 1
    try:
        info = _interroger(client, cve, cle, echeance)
        _ecrire(conn, cve, info)
    except EcheanceDepassee:
        rapport.interroges -= 1
        return False
    except Exception as e:  # noqa: BLE001 - isolé par CVE : réseau, JSON, base, récursion
        return _echec(conn, cve, e, rapport)
    if info.cvss is None:
        rapport.sans_score += 1
    else:
        rapport.avec_score += 1
    return True


def _echec(conn: psycopg.Connection, cve: str, erreur: Exception, rapport: RapportCve) -> bool:
    """Compte et mémorise l'échec ; faux si NVD refuse (limite de débit), sans en blâmer la CVE."""
    rapport.echecs += 1
    statut = erreur.response.status_code if isinstance(erreur, httpx.HTTPStatusError) else None
    log.warning("NVD : %s en échec (%s %s)", cve, type(erreur).__name__, statut or "")
    rapport.limite_debit = statut in _REFUS
    if rapport.limite_debit:
        return False
    try:
        _memoriser_echec(conn, cve)
    except psycopg.Error:
        log.exception("NVD : échec de %s non mémorisé", cve)
    return True
