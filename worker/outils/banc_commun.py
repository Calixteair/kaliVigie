"""Briques communes des bancs d'essai P3 : échantillon, client, résultats JSON, budget.

Les résultats bruts vont dans `worker/outils/resultats/` (ignoré par git : ils contiennent des
extraits d'articles).
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
from itertools import zip_longest
from pathlib import Path
from typing import Any

import psycopg

from kalivigie_worker.config import Config
from kalivigie_worker.llm import LlmClient

RESULTATS = Path(__file__).resolve().parent / "resultats"
GRAINE = 20261211
NB_MULTI, NB_MONO = 50, 10


def slug(modele: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", modele.lower()).strip("-")


def charger(chemin: Path) -> dict[str, Any]:
    return json.loads(chemin.read_text()) if chemin.exists() else {}


def sauver(chemin: Path, donnees: dict[str, Any]) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=1))


def _quotas(tailles: dict[str, int], total: int) -> dict[str, int]:
    """Répartition équitable de `total` entre domaines, plafonnée à leur taille."""
    quotas = dict.fromkeys(tailles, 0)
    while sum(quotas.values()) < min(total, sum(tailles.values())):
        for dom in sorted(tailles, key=lambda d: quotas[d]):
            if quotas[dom] < tailles[dom] and sum(quotas.values()) < total:
                quotas[dom] += 1
    return quotas


def echantillon(conn: psycopg.Connection) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """(sujets d'au moins 2 articles, sujets d'un article), couples (id, domaine).

    Les sujets multi-articles sont entrelacés par domaine : tout préfixe reste équilibré.
    """
    rng = random.Random(GRAINE)  # noqa: S311  (échantillon reproductible, pas de secret)
    lignes = conn.execute(
        "select id, domaines[1], nb_articles from sujets "
        "where cardinality(domaines) > 0 order by id"
    ).fetchall()
    multi: dict[str, list[int]] = {}
    mono: list[tuple[int, str]] = []
    for sid, dom, nb in lignes:
        if nb >= 2:
            multi.setdefault(dom, []).append(sid)
        elif nb == 1:
            mono.append((sid, dom))
    quotas = _quotas({d: len(v) for d, v in multi.items()}, NB_MULTI)
    choisis = {d: rng.sample(multi[d], q) for d, q in sorted(quotas.items())}
    rondes = zip_longest(*[[(s, d) for s in v] for d, v in choisis.items()])
    return [x for ronde in rondes for x in ronde if x], rng.sample(mono, min(NB_MONO, len(mono)))


def bilan_appels(
    conn: psycopg.Connection, tache: str, sujet_id: int, modele: str, depuis_id: int
) -> dict[str, float]:
    """Coût, latence et nombre d'appels journalisés pour (tâche, sujet, modèle) depuis `depuis_id`.

    Passe par le journal plutôt que par la dépense globale : plusieurs séries peuvent tourner
    en parallèle.
    """
    ok, json_invalide, cout, ms = conn.execute(
        "select count(*) filter (where statut = 'ok'), "
        "count(*) filter (where statut = 'json_invalide'), "
        "coalesce(sum(cout_usd), 0), coalesce(sum(latence_ms), 0) from llm_calls "
        "where id > %s and tache = %s and sujet_id = %s and modele = %s",
        (depuis_id, tache, sujet_id, modele),
    ).fetchone()  # type: ignore[misc]
    return {"ok": ok, "json_invalide": json_invalide, "cout": float(cout), "latence_ms": int(ms)}


def dernier_id(conn: psycopg.Connection) -> int:
    row = conn.execute("select coalesce(max(id), 0) from llm_calls").fetchone()
    return int(row[0]) if row else 0


def ajouter_plafond(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--plafond",
        type=float,
        help="dépense maximale du banc en USD (obligatoire hors --agreger)",
    )


def client_banc(conn: psycopg.Connection, config: Config, plafond: float | None) -> LlmClient:
    """Client plafonné à `plafond` USD de dépense nouvelle (sans dépasser le budget mensuel)."""
    if plafond is None or not math.isfinite(plafond) or plafond <= 0:
        raise SystemExit("--plafond (USD, nombre strictement positif) est obligatoire")
    with LlmClient(conn, None, 0.0) as sonde:
        initiale = sonde.depense_du_mois()
    budget = min(config.llm_budget_mensuel_usd, initiale + plafond)
    return LlmClient(conn, config.openrouter_api_key, budget)
