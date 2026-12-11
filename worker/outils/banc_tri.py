"""Banc d'essai du tri « nouveau ou redite » (P3) : accord de 3 candidats avec un modèle fort.

    DATABASE_URL=... OPENROUTER_API_KEY=... \\
        python worker/outils/banc_tri.py --plafond 1.5 [--paires 50] [--agreger]

Paires (sujet, nouvel article) tirées des sujets réels d'au moins 2 articles : l'article le plus
récent face aux autres. Résultats bruts dans `worker/outils/resultats/tri_*.json`.
"""

from __future__ import annotations

import argparse
import sys
import time
from typing import Any

import psycopg
from banc_commun import (
    RESULTATS,
    ajouter_plafond,
    bilan_appels,
    charger,
    client_banc,
    dernier_id,
    echantillon,
    sauver,
    slug,
)

from kalivigie_worker.config import ConfigError, load_config
from kalivigie_worker.db import connect
from kalivigie_worker.llm import BudgetDepasse, LlmClient, LlmError
from kalivigie_worker.tri import TACHE, ArticleTri, SujetTri, trier

REFERENCE = "anthropic/claude-sonnet-5.5"
CANDIDATS = (
    "mistralai/mistral-small-2603",
    "google/gemini-3.1-flash-lite",
    "anthropic/claude-haiku-5.5",
)
DEBUT_AUTRES = 200  # caractères du début des autres articles montrés avec leur titre


def charger_paire(conn: psycopg.Connection, sujet_id: int) -> tuple[SujetTri, ArticleTri]:
    """Le plus récent article du sujet, et le sujet décrit par les titres et débuts des autres."""
    lignes = conn.execute(
        "select a.id, a.titre, a.contenu, s.titre from sujet_articles sa "
        "join articles a on a.id = sa.article_id join sujets s on s.id = sa.sujet_id "
        "where sa.sujet_id = %s order by coalesce(a.publie_le, a.collecte_le) desc, a.id desc",
        (sujet_id,),
    ).fetchall()
    (aid, titre, contenu, sujet_titre), autres = lignes[0], lignes[1:]
    resume = "\n".join(f"{t} : {c[:DEBUT_AUTRES]}" for _, t, c, _ in autres)
    return SujetTri(sujet_titre, resume=resume), ArticleTri(titre, contenu, id=aid)


def verdict(conn: psycopg.Connection, client: LlmClient, modele: str, sid: int) -> dict[str, Any]:
    sujet, article = charger_paire(conn, sid)
    depart, debut = dernier_id(conn), time.monotonic()
    try:
        res = trier(client, sujet, article, modele, sid, raisonnement=modele == REFERENCE)
    except BudgetDepasse:
        raise
    except LlmError as exc:
        return {"erreur": str(exc)[:200]}
    bilan = bilan_appels(conn, TACHE, sid, modele, depart)
    return {
        "apporte": res.apporte,
        "quoi": res.quoi,
        "urgent": res.urgent,
        "cout": bilan["cout"],
        "latence_s": round(time.monotonic() - debut, 2),
    }


def lancer(conn: psycopg.Connection, client: LlmClient, modele: str, ids: list[int]) -> bool:
    """Mesure les sujets restants ; faux si la série doit s'arrêter (plafond, client fermé)."""
    chemin = RESULTATS / f"tri_{slug(modele)}.json"
    donnees = charger(chemin)
    for sid in ids:
        if str(sid) in donnees and "erreur" not in donnees[str(sid)]:
            continue
        if client.ferme:
            print(f"arrêt : {client.raison_fermeture}", file=sys.stderr)
            return False
        try:
            donnees[str(sid)] = verdict(conn, client, modele, sid)
        except BudgetDepasse as exc:
            print(f"arrêt : {exc}", file=sys.stderr)
            return False
        sauver(chemin, donnees)
        print(f"{modele} sujet {sid} : {donnees[str(sid)]}", flush=True)
    return True


def mesurer(ref: dict[str, Any], cand: dict[str, Any], ids: list[int]) -> dict[str, float]:
    paires = [
        (ref[str(i)], cand[str(i)])
        for i in ids
        if "apporte" in ref.get(str(i), {}) and "apporte" in cand.get(str(i), {})
    ]
    n = len(paires) or 1
    return {
        "n": len(paires),
        "exactitude": sum(r["apporte"] == c["apporte"] for r, c in paires) / n,
        "faux_nouveau": sum(c["apporte"] and not r["apporte"] for r, c in paires),
        "faux_redite": sum(r["apporte"] and not c["apporte"] for r, c in paires),
        "urgent_accord": sum(r["urgent"] == c["urgent"] for r, c in paires) / n,
        "cout_par_paire": sum(c["cout"] for _, c in paires) / n,
        "latence_s": sum(c["latence_s"] for _, c in paires) / n,
    }


def agreger(ids: list[int]) -> None:
    ref = charger(RESULTATS / f"tri_{slug(REFERENCE)}.json")
    pos = sum(ref[str(i)]["apporte"] for i in ids if "apporte" in ref.get(str(i), {}))
    print(f"référence {REFERENCE} : {pos} « nouveau » sur {len(ids)} paires")
    for modele in CANDIDATS:
        cand = charger(RESULTATS / f"tri_{slug(modele)}.json")
        print(modele, {k: round(v, 4) for k, v in mesurer(ref, cand, ids).items()})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--paires", type=int, default=50)
    parser.add_argument("--agreger", action="store_true", help="calcule les tableaux seulement")
    ajouter_plafond(parser)
    args = parser.parse_args(argv)
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"configuration : {exc}", file=sys.stderr)
        return 2
    with connect(config.database_url) as conn:
        ids = [sid for sid, _ in echantillon(conn)[0]][: args.paires]
        if not args.agreger:
            with client_banc(conn, config, args.plafond) as client:
                for modele in (REFERENCE, *CANDIDATS):
                    if not lancer(conn, client, modele, ids):
                        break
        agreger(ids)
    return 0


if __name__ == "__main__":
    sys.exit(main())
