"""Inventaire des produits suivis : table `inventaire` (V0 : global à l'instance, user_id NULL)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import psycopg

__all__ = ["MARQUEUR_INVENTAIRE", "Produit", "ajouter", "charger", "normaliser_alias", "retirer"]

MAX_PRODUIT = 100
# Clé de worker_state posée par le trigger de la table (0005) quand une ligne change vraiment.
MARQUEUR_INVENTAIRE = "inventaire_maj_le"
MIN_NOM = 3  # en dessous, le nom se retrouve dans trop de textes (« Go », « C »)


@dataclass(frozen=True)
class Produit:
    nom: str
    alias: tuple[str, ...] = ()


def normaliser_alias(alias: Iterable[str]) -> list[str]:
    """Alias sans blancs ni doublons (casse comprise), dans l'ordre donné."""
    vus: dict[str, str] = {}
    for a in alias:
        propre = a.strip()
        if propre:
            vus.setdefault(propre.casefold(), propre)
    return list(vus.values())


def _nom_valide(produit: str) -> str:
    nom = produit.strip()
    if not nom or len(nom) > MAX_PRODUIT:
        raise ValueError(f"nom de produit vide ou de plus de {MAX_PRODUIT} caractères")
    return nom


def _nom_assez_long(nom: str) -> str:
    if len(nom) < MIN_NOM:
        raise ValueError(
            f"« {nom} » a moins de {MIN_NOM} caractères et se retrouverait dans trop de textes : "
            "ajoute un alias explicite (par exemple « golang » pour Go)"
        )
    return nom


def _alias_valides(alias: Iterable[str]) -> list[str]:
    propres = normaliser_alias(alias)
    for a in propres:
        _nom_assez_long(a)
        if len(a) > MAX_PRODUIT:
            raise ValueError(f"alias de plus de {MAX_PRODUIT} caractères")
    return propres


def charger(conn: psycopg.Connection) -> list[Produit]:
    """Tous les produits : en V0 un seul utilisateur, l'inventaire global fait foi."""
    rows = conn.execute("select produit, alias from inventaire order by lower(produit)").fetchall()
    return [Produit(r[0], tuple(r[1])) for r in rows]


def ajouter(conn: psycopg.Connection, produit: str, alias: Iterable[str] | None = None) -> bool:
    """Ajoute un produit global ; vrai s'il est nouveau.

    Pour un produit déjà présent, `alias` None garde ses alias, une liste (même vide) les remplace.
    Nom et alias de moins de 3 caractères sont refusés (`ValueError`). Le marqueur de
    réévaluation est posé par le trigger de la table, seulement si une ligne change.
    """
    nom = _nom_assez_long(_nom_valide(produit))
    nouveaux = None if alias is None else _alias_valides(alias)
    with conn.transaction():
        cur = conn.execute(
            "update inventaire set alias = coalesce(%s, alias)"
            " where user_id is null and lower(produit) = lower(%s)",
            (nouveaux, nom),
        )
        if not cur.rowcount:
            conn.execute(
                "insert into inventaire (user_id, produit, alias) values (null, %s, %s)",
                (nom, nouveaux or []),
            )
    return not cur.rowcount


def retirer(conn: psycopg.Connection, produit: str) -> bool:
    """Retire un produit global (sans tenir compte de la casse) ; vrai s'il existait."""
    nom = _nom_valide(produit)
    cur = conn.execute(
        "delete from inventaire where user_id is null and lower(produit) = lower(%s)", (nom,)
    )
    return cur.rowcount > 0
