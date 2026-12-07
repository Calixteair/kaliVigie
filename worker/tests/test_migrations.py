import hashlib
import re
from pathlib import Path

import psycopg
import pytest

from kalivigie_worker import migrations


def test_ordre_decouverte(mig_dir: Path) -> None:
    assert [p.name for p in migrations.discover(mig_dir)] == ["0001_a.sql", "0002_b.sql"]


def test_dossier_absent(tmp_path: Path) -> None:
    with pytest.raises(migrations.MigrationError):
        migrations.discover(tmp_path / "absent")


def test_en_attente_ne_cree_rien(conn: psycopg.Connection, mig_dir: Path) -> None:
    assert [p.stem for p in migrations.pending(conn, mig_dir)] == ["0001_a", "0002_b"]
    assert migrations.applied_versions(conn) == {}


def test_migrate_ordre_et_idempotence(conn: psycopg.Connection, mig_dir: Path) -> None:
    assert migrations.migrate(conn, mig_dir) == ["0001_a", "0002_b"]
    assert migrations.migrate(conn, mig_dir) == []
    assert migrations.pending(conn, mig_dir) == []
    assert set(migrations.applied_versions(conn)) == {"0001_a", "0002_b"}


def test_nouvelle_migration_detectee(conn: psycopg.Connection, mig_dir: Path) -> None:
    migrations.migrate(conn, mig_dir)
    (mig_dir / "0003_c.sql").write_text("create table c (id int);")
    assert [p.stem for p in migrations.pending(conn, mig_dir)] == ["0003_c"]


def test_echec_rollback(conn: psycopg.Connection, mig_dir: Path) -> None:
    (mig_dir / "0003_bad.sql").write_text("create table c (id int); select * from inexistante;")
    with pytest.raises(migrations.MigrationError):
        migrations.migrate(conn, mig_dir)
    assert set(migrations.applied_versions(conn)) == {"0001_a", "0002_b"}
    assert conn.execute("select to_regclass('c')").fetchone() == (None,)


def test_numero_en_double(mig_dir: Path) -> None:
    (mig_dir / "0002_autre.sql").write_text("select 1;")
    with pytest.raises(migrations.MigrationError, match="0002"):
        migrations.discover(mig_dir)


def test_somme_enregistree(conn: psycopg.Connection, mig_dir: Path) -> None:
    migrations.migrate(conn, mig_dir)
    expected = hashlib.sha256((mig_dir / "0001_a.sql").read_bytes()).hexdigest()
    assert migrations.applied_versions(conn)["0001_a"] == expected


def test_migration_appliquee_modifiee(conn: psycopg.Connection, mig_dir: Path) -> None:
    migrations.migrate(conn, mig_dir)
    (mig_dir / "0001_a.sql").write_text("create table a (id int, x int);")
    with pytest.raises(migrations.MigrationError, match="modifiée"):
        migrations.pending(conn, mig_dir)
    with pytest.raises(migrations.MigrationError, match="modifiée"):
        migrations.migrate(conn, mig_dir)


def test_table_de_suivi_ancienne_sans_checksum(conn: psycopg.Connection, mig_dir: Path) -> None:
    conn.execute("create table schema_migrations (version text primary key)")
    conn.execute("insert into schema_migrations (version) values ('0001_a')")
    with pytest.raises(migrations.MigrationError, match="checksum"):
        migrations.pending(conn, mig_dir)
    conn.execute("create table a (id int)")
    assert migrations.migrate(conn, mig_dir) == ["0002_b"]


def test_lecture_impossible(mig_dir: Path) -> None:
    (mig_dir / "0003_latin.sql").write_bytes("select 'é';".encode("latin-1"))
    with pytest.raises(migrations.MigrationError, match="0003_latin"):
        migrations.read_migration(mig_dir / "0003_latin.sql")
    with pytest.raises(migrations.MigrationError, match="0009"):
        migrations.read_migration(mig_dir / "0009_absent.sql")


REAL_MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"


def _declared_tables() -> set[str]:
    """Tables déclarées par `create table` dans les fichiers du dépôt."""
    pattern = re.compile(r"^\s*create table\s+(?:if not exists\s+)?(\w+)", re.I | re.M)
    return {
        name
        for path in REAL_MIGRATIONS.glob("*.sql")
        for name in pattern.findall(path.read_text(encoding="utf-8"))
    }


def test_vraie_migration(conn: psycopg.Connection) -> None:
    """Applique db/migrations du dépôt ; `vector` vit dans public, d'où le search_path."""
    schema = conn.execute("select current_schema()").fetchone()[0]  # type: ignore[index]
    conn.execute("create extension if not exists vector schema public")
    conn.execute(f"set search_path = {schema}, public")
    applied = migrations.migrate(conn, REAL_MIGRATIONS)
    assert applied == [p.stem for p in migrations.discover(REAL_MIGRATIONS)]
    tables = {
        row[0]
        for row in conn.execute(
            "select table_name from information_schema.tables where table_schema = %s", (schema,)
        )
    }
    assert _declared_tables() <= tables
    assert {"users", "articles", "sources"} <= tables
    assert migrations.pending(conn, REAL_MIGRATIONS) == []
