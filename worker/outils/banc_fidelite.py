"""Banc des juges de fidélité (P3) : quel modèle relit le mieux les paires (phrase, citation) ?

    DATABASE_URL=... OPENROUTER_API_KEY=... \\
        python worker/outils/banc_fidelite.py --modele M [--modele M2 ...] --plafond 0.1 [--serie S]
    python worker/outils/banc_fidelite.py --agreger [--serie S]

Le jeu de paires `worker/outils/resultats/fidelite_paires.json` (phrases du résumeur, paires piégées
et paires fidèles délicates, avec l'étiquette posée à la main : `fidele`, `raison`, `douteux`) est
rejoué avec `juger_fidelite` du module de production, dans les conditions réelles : un appel par
groupe (un groupe = un résumé), indices de noms propres absents de la citation. Mesures par
candidat : accord avec les étiquettes, rappel des infidèles, faux retraits, pièges détectés, JSON
invalides, coût et latence. Résultats bruts dans `worker/outils/resultats/fidelite[-SERIE]/`
(extraits d'articles : ne pas versionner).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from banc_commun import RESULTATS, ajouter_plafond, charger, client_banc, sauver, slug

from kalivigie_worker.citations import noms_absents
from kalivigie_worker.config import ConfigError, load_config
from kalivigie_worker.db import connect
from kalivigie_worker.fidelite import juger_fidelite
from kalivigie_worker.llm import BudgetDepasse, JsonInvalide, LlmClient, LlmError

CANDIDATS = (
    "mistralai/mistral-small-2603",
    "openai/gpt-5.4-mini",
    "google/gemini-3.8-flash",
    "anthropic/claude-sonnet-5.5",
)
PAIRES = RESULTATS / "fidelite_paires.json"
APPELS_PAR_RESUME = 1.5  # journal de dev : 67 appels de fidélité pour 44 résumés (relance comprise)
Groupes = dict[str, list[dict[str, Any]]]


def charger_groupes(chemin: Path = PAIRES) -> Groupes:
    """Paires étiquetées, regroupées comme au résumé (une liste par résumé)."""
    groupes: Groupes = {}
    for paire in charger_liste(chemin):
        groupes.setdefault(str(paire["groupe"]), []).append(paire)
    return groupes


def charger_liste(chemin: Path) -> list[dict[str, Any]]:
    donnees = json.loads(chemin.read_text())
    if not isinstance(donnees, list):
        raise SystemExit(f"{chemin} : liste de paires attendue")
    return donnees


def dossier(serie: str) -> Path:
    return RESULTATS / (f"fidelite-{serie}" if serie else "fidelite")


def juger_groupe(
    client: LlmClient, modele: str, paires: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    """Un appel de production pour un groupe ; l'échec est consigné, pas levé (sauf budget)."""
    couples = [(p["phrase"], p["citation"]) for p in paires]
    indices = [sorted(noms_absents(phrase, citation)) for phrase, citation in couples]
    debut = time.monotonic()
    rec: dict[str, Any] = {"n": len(couples)}
    try:
        verdicts = juger_fidelite(client, couples, modele, indices=indices)
        rec["verdicts"] = [{"fidele": v.fidele, "manque": v.manque} for v in verdicts]
    except BudgetDepasse:
        raise
    except JsonInvalide as exc:
        rec["json_invalide"] = str(exc)[:200]
    except LlmError as exc:
        rec["erreur"] = str(exc)[:200]
    rec["cout"] = client.dernier_cout
    rec["latence_s"] = round(time.monotonic() - debut, 2)
    return rec


def lancer(client: LlmClient, modele: str, groupes: Groupes, chemin: Path, limite: int) -> None:
    donnees = charger(chemin)
    for nom, paires in list(groupes.items())[:limite]:
        if client.ferme:
            print(f"arrêt : {client.raison_fermeture}", file=sys.stderr)
            break
        if (
            nom in donnees
        ):  # un groupe en échec n'est pas rejoué : le taux d'échec fait partie du résultat
            continue
        try:
            donnees[nom] = juger_groupe(client, modele, paires)
        except BudgetDepasse as exc:
            print(f"arrêt : {exc}", file=sys.stderr)
            break
        sauver(chemin, donnees)
        print(modele, nom, "ok" if "verdicts" in donnees[nom] else "ECHEC", flush=True)
    sauver(chemin, donnees)


def _taux(num: int, den: int) -> float:
    return round(num / den, 3) if den else 0.0


def mesurer(
    groupes: Groupes, donnees: dict[str, Any], sans_douteux: bool = False
) -> dict[str, Any]:
    """Métriques d'un candidat : seules les paires effectivement jugées comptent."""
    jugees: list[tuple[dict[str, Any], bool]] = []
    for nom, paires in groupes.items():
        for paire, verdict in zip(paires, donnees.get(nom, {}).get("verdicts", []), strict=False):
            if not (sans_douteux and paire["douteux"]):
                jugees.append((paire, verdict["fidele"]))
    infideles = [(p, v) for p, v in jugees if not p["fidele"]]
    fideles = [(p, v) for p, v in jugees if p["fidele"]]
    pieges = [(p, v) for p, v in infideles if p["type"] == "piege"]
    return {
        "paires": len(jugees),
        "accord": _taux(sum(v == p["fidele"] for p, v in jugees), len(jugees)),
        "rappel_infideles": _taux(sum(not v for _, v in infideles), len(infideles)),
        "infideles_ratees": sum(v for _, v in infideles),
        "faux_retraits": sum(not v for _, v in fideles),
        "taux_faux_retraits": _taux(sum(not v for _, v in fideles), len(fideles)),
        "pieges": f"{sum(not v for _, v in pieges)}/{len(pieges)}",
    }


def couts(groupes: Groupes, donnees: dict[str, Any]) -> dict[str, Any]:
    recs = [donnees[n] for n in groupes if n in donnees]
    n = len(recs) or 1
    return {
        "groupes": len(recs),
        "json_invalides": sum("json_invalide" in r for r in recs),
        "autres_erreurs": sum("erreur" in r for r in recs),
        "cout_appel": round(sum(r["cout"] for r in recs) / n, 6),
        "cout_resume": round(APPELS_PAR_RESUME * sum(r["cout"] for r in recs) / n, 6),
        "latence_s": round(sum(r["latence_s"] for r in recs) / n, 2),
        "cout_total": round(sum(r["cout"] for r in recs), 4),
    }


def erreurs_communes(groupes: Groupes, tous: dict[str, dict[str, Any]]) -> list[str]:
    """Paires mal jugées par tous les candidats qui ont répondu : la consigne est en cause."""
    communes = []
    for nom, paires in groupes.items():
        for i, paire in enumerate(paires):
            verdicts = [
                d[nom]["verdicts"][i]["fidele"]
                for d in tous.values()
                if "verdicts" in d.get(nom, {})
            ]
            if verdicts and all(v != paire["fidele"] for v in verdicts):
                communes.append(f"[{paire['id']}] {'fidèle' if paire['fidele'] else 'infidèle'}")
    return communes


def agreger(groupes: Groupes, serie: str) -> None:
    tous = {m: charger(dossier(serie) / f"{slug(m)}.json") for m in CANDIDATS}
    for modele, donnees in tous.items():
        if not donnees:
            continue
        print(modele)
        print("  toutes   ", mesurer(groupes, donnees))
        print("  sûres    ", mesurer(groupes, donnees, sans_douteux=True))
        print("  coût     ", couts(groupes, donnees))
    print("erreurs communes à tous :", ", ".join(erreurs_communes(groupes, tous)) or "aucune")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--modele", action="append", choices=CANDIDATS, help="répétable")
    parser.add_argument("--serie", default="", help="sous-dossier de résultats (autre consigne)")
    parser.add_argument("--limite", type=int, default=1000, help="groupes traités au plus")
    parser.add_argument("--agreger", action="store_true", help="calcule les tableaux seulement")
    ajouter_plafond(parser)
    args = parser.parse_args(argv)
    groupes = charger_groupes()
    if not args.agreger:
        if not args.modele:
            parser.error("--modele ou --agreger requis")
        try:
            config = load_config()
        except ConfigError as exc:
            print(f"configuration : {exc}", file=sys.stderr)
            return 2
        with (
            connect(config.database_url) as conn,
            client_banc(conn, config, args.plafond) as client,
        ):
            for modele in args.modele:
                chemin = dossier(args.serie) / f"{slug(modele)}.json"
                lancer(client, modele, groupes, chemin, args.limite)
    agreger(groupes, args.serie)
    return 0


if __name__ == "__main__":
    sys.exit(main())
