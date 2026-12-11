"""Résume un sujet existant et affiche la vérification des citations (n'écrit rien en base).

    DATABASE_URL=... OPENROUTER_API_KEY=... python worker/outils/resumer.py --sujet 12 [--modele M]

Lecture seule sur les sujets et les articles ; seul le journal `llm_calls` est alimenté (coût).
"""

from __future__ import annotations

import argparse
import sys

from kalivigie_worker.config import ConfigError, load_config
from kalivigie_worker.db import connect
from kalivigie_worker.llm import LlmClient, LlmError
from kalivigie_worker.resume import (
    Resume,
    SujetResume,
    charger_sujet,
    resumer,
)


def afficher(sujet: SujetResume, resume: Resume) -> None:
    print(f"Sujet {sujet.id} : {sujet.titre}\nTitre du résumé : {resume.titre}\n")
    for i, p in enumerate(resume.phrases):
        print(f"[{i + 1}] {p.phrase}\n    (article {p.article_id}) « {p.citation} »")
    for r in resume.phrases_retirees:
        print(f"[retirée] {r.phrase.phrase}\n    « {r.phrase.citation} »\n    raison : {r.raison}")
    etat = "vérifié" if resume.verifie else "NON vérifié"
    controle = "oui" if resume.fidelite_controlee else "NON (juge indisponible)"
    print(
        f"\nRésumé {etat} ; phrases retirées : {resume.retirees} ; fidélité contrôlée : "
        f"{controle} ; modèle {resume.modele} ; coût {resume.cout_usd:.5f} USD"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sujet", type=int, required=True)
    parser.add_argument("--modele", default=None, help="défaut : LLM_MODELE_RESUME")
    args = parser.parse_args(argv)
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"configuration : {exc}", file=sys.stderr)
        return 2
    with connect(config.database_url) as conn:
        charge = charger_sujet(conn, args.sujet)
        if charge is None:
            print(f"sujet {args.sujet} introuvable", file=sys.stderr)
            return 1
        client = LlmClient(conn, config.openrouter_api_key, config.llm_budget_mensuel_usd)
        with client:
            try:
                resume = resumer(
                    client,
                    *charge,
                    modele=args.modele or config.llm_modele_resume,
                    modele_fidelite=config.llm_modele_fidelite,
                )
            except LlmError as exc:
                print(f"résumé impossible : {exc}", file=sys.stderr)
                return 1
    afficher(charge[0], resume)
    return 0 if resume.verifie else 3


if __name__ == "__main__":
    sys.exit(main())
