"""Initialisation de la base : rôles et base de Miniflux, droits du rôle applicatif.

Les rôles sont globaux au cluster : chaque test travaille sous des noms uniques (le paramètre
`noms` de `initialiser`) et défait ce qu'il a créé, pour ne jamais toucher aux vrais rôles
d'une base de dev. Il faut un compte superuser (DATABASE_URL de la CI et du compose de dev).
"""

import base64
import hashlib
import hmac
import os
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from kalivigie_worker import initbase, migrations
from kalivigie_worker.db import connect

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"
INIT_DEV = Path(__file__).resolve().parents[2] / "db" / "init" / "01-roles.sh"


@dataclass(frozen=True)
class Noms:
    role_app: str
    role_miniflux: str
    base_miniflux: str

    def kw(self) -> dict[str, str]:
        return {
            "role_app": self.role_app,
            "role_miniflux": self.role_miniflux,
            "base_miniflux": self.base_miniflux,
        }


@pytest.fixture
def admin() -> Iterator[psycopg.Connection]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL absente : tests base de données sautés")
    c = connect(url)
    if not c.execute("select rolsuper from pg_roles where rolname = current_user").fetchone()[0]:
        c.close()
        pytest.skip("compte superuser requis (création de rôles et de bases)")
    yield c
    c.close()


@pytest.fixture
def noms(admin: psycopg.Connection) -> Iterator[Noms]:
    s = uuid.uuid4().hex[:8]
    n = Noms(f"kv_app_{s}", f"kv_mf_{s}", f"kv_mf_{s}")
    yield n
    for base in (n.base_miniflux, f"kv_t_{s}"):
        admin.execute(
            sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(base))
        )
    for role in (n.role_app, n.role_miniflux):
        admin.execute(sql.SQL("drop role if exists {}").format(sql.Identifier(role)))


def attributs(conn: psycopg.Connection, role: str) -> tuple[bool, bool, bool, bool]:
    return conn.execute(
        "select rolcanlogin, rolsuper, rolcreatedb, rolcreaterole from pg_roles where rolname = %s",
        (role,),
    ).fetchone()


def mot_de_passe_valide(conn: psycopg.Connection, role: str, mdp: str) -> bool:
    """Compare le mot de passe au verificateur SCRAM stocké (sans connexion, donc sans pg_hba)."""
    stocke = conn.execute(
        "select rolpassword from pg_authid where rolname = %s", (role,)
    ).fetchone()
    m = re.fullmatch(r"SCRAM-SHA-256\$(\d+):([^$]+)\$([^:]+):(.+)", stocke[0])
    iterations, sel, cle_stockee = int(m[1]), base64.b64decode(m[2]), base64.b64decode(m[3])
    sale = hashlib.pbkdf2_hmac("sha256", mdp.encode(), sel, iterations)
    cle_client = hmac.digest(sale, b"Client Key", "sha256")
    return hmac.compare_digest(hashlib.sha256(cle_client).digest(), cle_stockee)


def test_base_neuve(admin: psycopg.Connection, noms: Noms) -> None:
    assert len(initbase.manquants(admin, **noms.kw())) == 3
    initbase.initialiser(admin, "mdp-app", "mdp-mf", **noms.kw())
    assert initbase.manquants(admin, **noms.kw()) == []
    # Comme db/init/01-roles.sh : connexion seule, ni superuser, ni createdb, ni createrole
    assert attributs(admin, noms.role_app) == (True, False, False, False)
    assert attributs(admin, noms.role_miniflux) == (True, False, False, False)
    proprietaire = admin.execute(
        "select pg_get_userbyid(datdba) from pg_database where datname = %s", (noms.base_miniflux,)
    ).fetchone()[0]
    assert proprietaire == noms.role_miniflux
    assert mot_de_passe_valide(admin, noms.role_app, "mdp-app")
    assert mot_de_passe_valide(admin, noms.role_miniflux, "mdp-mf")


def test_deuxieme_passage_idempotent(admin: psycopg.Connection, noms: Noms) -> None:
    initbase.initialiser(admin, "a", "m", **noms.kw())
    initbase.initialiser(admin, "a", "m", **noms.kw())
    assert initbase.manquants(admin, **noms.kw()) == []
    assert attributs(admin, noms.role_app) == (True, False, False, False)


def test_changement_de_mot_de_passe(admin: psycopg.Connection, noms: Noms) -> None:
    initbase.initialiser(admin, "ancien-app", "ancien-mf", **noms.kw())
    initbase.initialiser(admin, "nouveau-app", "nouveau-mf", **noms.kw())
    assert mot_de_passe_valide(admin, noms.role_app, "nouveau-app")
    assert not mot_de_passe_valide(admin, noms.role_app, "ancien-app")
    assert mot_de_passe_valide(admin, noms.role_miniflux, "nouveau-mf")


def test_mot_de_passe_hostile_traite_comme_une_valeur(
    admin: psycopg.Connection, noms: Noms
) -> None:
    mdp = "x'; drop role postgres; --\\\""
    initbase.initialiser(admin, mdp, mdp, **noms.kw())
    assert mot_de_passe_valide(admin, noms.role_app, mdp)


def test_attributs_et_proprietaire_retablis(admin: psycopg.Connection, noms: Noms) -> None:
    initbase.initialiser(admin, "a", "m", **noms.kw())
    admin.execute(sql.SQL("alter role {} createdb").format(sql.Identifier(noms.role_app)))
    admin.execute(
        sql.SQL("alter database {} owner to current_user").format(
            sql.Identifier(noms.base_miniflux)
        )
    )
    initbase.initialiser(admin, "a", "m", **noms.kw())
    assert attributs(admin, noms.role_app) == (True, False, False, False)
    assert (
        admin.execute(
            "select pg_get_userbyid(datdba) from pg_database where datname = %s",
            (noms.base_miniflux,),
        ).fetchone()[0]
        == noms.role_miniflux
    )


def test_droits_du_role_applicatif(admin: psycopg.Connection, noms: Noms, tmp_path: Path) -> None:
    """Après init-base puis migrations : DML sur les tables (anciennes et nouvelles), pas de DDL."""
    initbase.initialiser(admin, "a", "m", **noms.kw())
    base = noms.base_miniflux.replace("kv_mf_", "kv_t_")
    admin.execute(sql.SQL("create database {}").format(sql.Identifier(base)))
    # Les migrations nomment le rôle en dur : on lui substitue le rôle de test
    copie = tmp_path / "migrations"
    copie.mkdir()
    for f in MIGRATIONS.glob("*.sql"):
        (copie / f.name).write_text(f.read_text().replace("kalivigie_app", noms.role_app))
    with connect(os.environ["DATABASE_URL"], dbname=base) as conn:
        migrations.migrate(conn, copie)
        conn.execute(sql.SQL("set role {}").format(sql.Identifier(noms.role_app)))
        # 0001 (tables existantes) et 0005 (créée plus tard : droits par défaut)
        for table in ("users", "inventaire"):
            conn.execute(sql.SQL("select count(*) from {}").format(sql.Identifier(table)))
        conn.execute("insert into users (oidc_sub) values ('sub-test')")
        conn.execute("update users set email = 'a@b.c' where oidc_sub = 'sub-test'")
        conn.execute("delete from users where oidc_sub = 'sub-test'")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("create table intrus (id int)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("drop table users")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("alter table users add column x int")


def test_script_de_dev_et_initialisation_donnent_les_memes_noms() -> None:
    """01-roles.sh (dev) et initbase créent les mêmes objets, avec les mêmes attributs."""
    script = INIT_DEV.read_text()
    assert f"create role {initbase.ROLE_MINIFLUX} login" in script
    assert f"create database {initbase.BASE_MINIFLUX} owner {initbase.ROLE_MINIFLUX}" in script
    assert (
        f"create role {initbase.ROLE_APP} login password '{initbase.ROLE_APP}' "
        "nosuperuser nocreatedb nocreaterole"
    ) in script


def test_check_signale_l_initialisation_manquante(admin: psycopg.Connection, noms: Noms) -> None:
    assert initbase.manquants(admin, **noms.kw()) == [
        f"rôle {noms.role_app}",
        f"rôle {noms.role_miniflux}",
        f"base {noms.base_miniflux}",
    ]
