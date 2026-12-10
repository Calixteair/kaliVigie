"""Évalue le regroupement en sujets, en lecture seule sur la base (voir docs/p2-reglage.md).

    DATABASE_URL=postgresql://... python worker/outils/eval_regroupement.py [--graine N]

Sortie en markdown : nombre de sujets, distribution des tailles, plus gros sujets, puis un
échantillon reproductible d'articles rattachés à un sujet de 2 articles ou plus, avec les titres
des autres articles de leur sujet, à juger à la main.
"""

from __future__ import annotations

import argparse
import os
import random
import sys

import psycopg

TAILLES = ((1, 1), (2, 2), (3, 5), (6, 10), (11, 30), (31, None))
GROS_SUJETS = 8
TITRES_PAR_GROS_SUJET = 10
AUTRES_PAR_ECHANTILLON = 6


def _lire_seule(url: str) -> psycopg.Connection:
    conn = psycopg.connect(url, autocommit=True)
    conn.execute("set default_transaction_read_only = on")
    return conn


def _tailles(conn: psycopg.Connection) -> list[int]:
    rows = conn.execute(
        "select count(sa.article_id) from sujets s join sujet_articles sa on sa.sujet_id = s.id "
        "group by s.id"
    ).fetchall()
    return [r[0] for r in rows]


def _tranche(bas: int, haut: int | None) -> str:
    if haut is None:
        return f"{bas} et +"
    return str(bas) if bas == haut else f"{bas} à {haut}"


def rapport_tailles(tailles: list[int]) -> list[str]:
    total = len(tailles)
    singletons = sum(1 for t in tailles if t == 1)
    lignes = [
        f"- sujets : **{total}**",
        f"- sujets à un seul article : **{singletons}** ({100 * singletons / max(total, 1):.1f} %)",
        f"- plus gros sujet : **{max(tailles, default=0)}** articles",
        "",
        "| Taille | Sujets |",
        "|---|---|",
    ]
    for bas, haut in TAILLES:
        nb = sum(1 for t in tailles if t >= bas and (haut is None or t <= haut))
        lignes.append(f"| {_tranche(bas, haut)} | {nb} |")
    return lignes


def _titres(conn: psycopg.Connection, sujet_id: int, limite: int, sauf: int = 0) -> list[str]:
    rows = conn.execute(
        "select a.titre from sujet_articles sa join articles a on a.id = sa.article_id "
        "where sa.sujet_id = %s and a.id <> %s order by a.id limit %s",
        (sujet_id, sauf, limite),
    ).fetchall()
    return [r[0] for r in rows]


def rapport_gros_sujets(conn: psycopg.Connection) -> list[str]:
    rows = conn.execute(
        "select s.id, s.titre, s.domaines, count(*) n from sujets s "
        "join sujet_articles sa on sa.sujet_id = s.id group by s.id order by n desc, s.id limit %s",
        (GROS_SUJETS,),
    ).fetchall()
    lignes: list[str] = []
    for sujet_id, titre, domaines, n in rows:
        lignes += [f"### {n} articles : {titre} ({', '.join(domaines)})", ""]
        lignes += [f"- {t}" for t in _titres(conn, sujet_id, TITRES_PAR_GROS_SUJET)]
        lignes.append("")
    return lignes


def echantillon(conn: psycopg.Connection, graine: int, taille: int) -> list[tuple[int, str, int]]:
    """Couples (article, sujet) de sujets d'au moins 2 articles, tirés avec une graine fixée."""
    rows = conn.execute(
        "select sa.article_id, a.titre, sa.sujet_id from sujet_articles sa "
        "join articles a on a.id = sa.article_id "
        "where sa.sujet_id in "
        "(select sujet_id from sujet_articles group by 1 having count(*) >= 2) "
        "order by sa.article_id, sa.sujet_id"
    ).fetchall()
    return random.Random(graine).sample(rows, min(taille, len(rows)))  # noqa: S311 (échantillon, pas de crypto)


def rapport_echantillon(conn: psycopg.Connection, graine: int, taille: int) -> list[str]:
    lignes: list[str] = []
    for i, (article_id, titre, sujet_id) in enumerate(echantillon(conn, graine, taille), start=1):
        lignes += [f"**{i}. {titre}**  (article {article_id}, sujet {sujet_id})", ""]
        lignes += [f"- {t}" for t in _titres(conn, sujet_id, AUTRES_PAR_ECHANTILLON, article_id)]
        lignes.append("")
    return lignes


def echantillon_singletons(conn: psycopg.Connection, graine: int, taille: int) -> list[tuple]:
    """Articles seuls dans leur sujet, tirés avec une graine fixée : (article, titre, sujet)."""
    rows = conn.execute(
        "select sa.article_id, a.titre, sa.sujet_id from sujet_articles sa "
        "join articles a on a.id = sa.article_id "
        "where sa.sujet_id in (select sujet_id from sujet_articles group by 1 having count(*) = 1) "
        "order by sa.article_id"
    ).fetchall()
    return random.Random(graine).sample(rows, min(taille, len(rows)))  # noqa: S311


def _plus_proches(conn: psycopg.Connection, article_id: int, sujet_id: int) -> list[tuple]:
    """3 autres sujets les plus proches (cosinus recentré sur la moyenne des embeddings)."""
    return conn.execute(
        """
        with c as (select avg(embedding) v from articles where embedding is not null)
        select s.titre, s.nb_articles,
               1 - ((s.centroide - c.v) <=> (a.embedding - c.v)) as sim
        from articles a, c, sujets s
        where a.id = %s and s.id <> %s and s.centroide is not null
          and s.domaines && (select s2.domaines from sujets s2 where s2.id = %s)
        order by sim desc limit 3
        """,
        (article_id, sujet_id, sujet_id),
    ).fetchall()


def rapport_singletons(conn: psycopg.Connection, graine: int, taille: int) -> str:
    """Pour juger le rappel : existait-il un sujet du même fait précis pour chaque article seul ?"""
    lignes = [f"# Singletons (graine {graine}, {taille} articles)", ""]
    for i, (aid, titre, sid) in enumerate(echantillon_singletons(conn, graine, taille), start=1):
        lignes += [f"**{i}. {titre}**  (article {aid})", ""]
        lignes += [f"- {sim:.2f} ({n}) {t}" for t, n, sim in _plus_proches(conn, aid, sid)]
        lignes.append("")
    return "\n".join(lignes)


def rapport(conn: psycopg.Connection, graine: int, taille: int) -> str:
    parties = [
        "# Évaluation du regroupement",
        "",
        "## Tailles",
        "",
        *rapport_tailles(_tailles(conn)),
        "",
        "## Plus gros sujets",
        "",
        *rapport_gros_sujets(conn),
        f"## Échantillon (graine {graine}, {taille} articles)",
        "",
        *rapport_echantillon(conn, graine, taille),
    ]
    return "\n".join(parties)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--graine", type=int, default=42)
    parser.add_argument("--echantillon", type=int, default=100)
    parser.add_argument(
        "--singletons", type=int, metavar="N", help="rappel : N articles seuls et leurs 3 voisins"
    )
    args = parser.parse_args(argv)
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL est obligatoire", file=sys.stderr)
        return 1
    with _lire_seule(url) as conn:
        if args.singletons:
            print(rapport_singletons(conn, args.graine, args.singletons))
        else:
            print(rapport(conn, args.graine, args.echantillon))
    return 0


if __name__ == "__main__":
    sys.exit(main())
