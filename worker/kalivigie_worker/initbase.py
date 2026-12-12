"""Initialisation idempotente de l'instance Postgres : rôle applicatif, rôle et base de Miniflux.

Exécutée avec la connexion propriétaire (superuser du conteneur postgres) avant les migrations :
`0001_init.sql` accorde ses droits au rôle applicatif seulement s'il existe déjà. Les identifiants
(rôles, base) sont fixes ; les mots de passe, lus dans l'environnement, passent par
`sql.Literal` (échappement du serveur), jamais par concaténation, et sont remis à jour à chaque
passage. En dev, `db/init/01-roles.sh` produit le même résultat.
"""

from __future__ import annotations

import logging

import psycopg
from psycopg import sql

log = logging.getLogger(__name__)

ROLE_APP = "kalivigie_app"
ROLE_MINIFLUX = "miniflux"
BASE_MINIFLUX = "miniflux"
# Clé du verrou consultatif : deux initialisations simultanées se suivent au lieu de se disputer
LOCK_KEY = 0x6B76_6962  # "kvib"


def _role(conn: psycopg.Connection, nom: str, mot_de_passe: str) -> None:
    """Crée le rôle de connexion, ou remet à jour son mot de passe et ses attributs."""
    existe = conn.execute("select 1 from pg_roles where rolname = %s", (nom,)).fetchone()
    verbe = "alter" if existe else "create"
    conn.execute(
        sql.SQL("{} role {} login password {} nosuperuser nocreatedb nocreaterole").format(
            sql.SQL(verbe), sql.Identifier(nom), sql.Literal(mot_de_passe)
        )
    )
    log.info("rôle %s : %s", nom, "mis à jour" if existe else "créé")


def _base(conn: psycopg.Connection, nom: str, proprietaire: str) -> None:
    """Crée la base (hors transaction : connexion en autocommit) ou en rétablit le propriétaire."""
    row = conn.execute(
        "select pg_get_userbyid(datdba) from pg_database where datname = %s", (nom,)
    ).fetchone()
    if row is None:
        conn.execute(
            sql.SQL("create database {} owner {}").format(
                sql.Identifier(nom), sql.Identifier(proprietaire)
            )
        )
        log.info("base %s : créée", nom)
    elif row[0] != proprietaire:
        conn.execute(
            sql.SQL("alter database {} owner to {}").format(
                sql.Identifier(nom), sql.Identifier(proprietaire)
            )
        )
        log.info("base %s : propriétaire rétabli", nom)


def initialiser(
    conn: psycopg.Connection,
    mdp_app: str,
    mdp_miniflux: str,
    *,
    role_app: str = ROLE_APP,
    role_miniflux: str = ROLE_MINIFLUX,
    base_miniflux: str = BASE_MINIFLUX,
) -> None:
    """Crée ou met à jour les deux rôles, puis la base de Miniflux. `conn` : autocommit.

    Les noms ne se changent que pour les tests (un cluster partagé ne doit pas perdre ses vrais
    rôles) ; la prod et le dev gardent les valeurs par défaut.
    """
    conn.execute("select pg_advisory_lock(%s)", (LOCK_KEY,))
    try:
        _role(conn, role_app, mdp_app)
        _role(conn, role_miniflux, mdp_miniflux)
        _base(conn, base_miniflux, role_miniflux)
    finally:
        conn.execute("select pg_advisory_unlock(%s)", (LOCK_KEY,))


def manquants(
    conn: psycopg.Connection,
    *,
    role_app: str = ROLE_APP,
    role_miniflux: str = ROLE_MINIFLUX,
    base_miniflux: str = BASE_MINIFLUX,
) -> list[str]:
    """Éléments d'initialisation absents (liste vide : faite) ; ne lit ni mot de passe ni droit."""
    roles = {
        r[0]
        for r in conn.execute(
            "select rolname from pg_roles where rolname = any(%s)", ([role_app, role_miniflux],)
        )
    }
    bases = {
        r[0]
        for r in conn.execute(
            "select datname from pg_database where datname = %s", (base_miniflux,)
        )
    }
    absents = [f"rôle {r}" for r in (role_app, role_miniflux) if r not in roles]
    return absents + ([] if base_miniflux in bases else [f"base {base_miniflux}"])
