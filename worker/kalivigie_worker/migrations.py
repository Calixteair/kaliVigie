"""Application des migrations SQL `NNNN_nom.sql`, en avant seulement."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg

log = logging.getLogger(__name__)

# Clé du verrou consultatif : empêche deux migrations simultanées.
LOCK_KEY = 0x6B76_6D69  # "kvmi"

_CREATE_TABLE = """
create table if not exists schema_migrations (
    version text primary key,
    applied_at timestamptz not null default now(),
    checksum text
)
"""
_ADD_CHECKSUM = "alter table schema_migrations add column if not exists checksum text"


class MigrationError(RuntimeError):
    """Échec d'une migration (la transaction du fichier est annulée)."""


def discover(directory: Path) -> list[Path]:
    """Fichiers de migration triés par nom ; un numéro `NNNN` ne peut apparaître qu'une fois."""
    if not directory.is_dir():
        raise MigrationError(f"dossier de migrations introuvable : {directory}")
    files = sorted(directory.glob("[0-9][0-9][0-9][0-9]_*.sql"), key=lambda p: p.name)
    seen: dict[str, str] = {}
    for path in files:
        number = path.name[:4]
        if number in seen:
            raise MigrationError(f"numéro {number} en double : {seen[number]} et {path.name}")
        seen[number] = path.name
    return files


def read_migration(path: Path) -> tuple[str, str]:
    """Contenu SQL et somme sha256 du fichier ; toute erreur de lecture devient MigrationError."""
    try:
        raw = path.read_bytes()
        return raw.decode("utf-8"), hashlib.sha256(raw).hexdigest()
    except (OSError, UnicodeDecodeError) as exc:
        raise MigrationError(f"{path.name} : lecture impossible ({exc})") from exc


def applied_versions(conn: psycopg.Connection) -> dict[str, str | None]:
    """Versions déjà appliquées et leur somme ; vide si la table de suivi n'existe pas encore."""
    exists = conn.execute("select to_regclass('schema_migrations')").fetchone()
    if exists is None or exists[0] is None:
        return {}
    try:
        rows = conn.execute("select version, checksum from schema_migrations").fetchall()
    except psycopg.errors.UndefinedColumn as exc:
        raise MigrationError("schema_migrations sans colonne checksum : lancer migrate") from exc
    return dict(rows)


def pending(conn: psycopg.Connection, directory: Path) -> list[Path]:
    """Migrations non appliquées (sans rien écrire) ; échoue si une migration appliquée a changé."""
    done = applied_versions(conn)
    waiting: list[Path] = []
    for path in discover(directory):
        if path.stem not in done:
            waiting.append(path)
            continue
        recorded = done[path.stem]
        if recorded is not None and recorded != read_migration(path)[1]:
            raise MigrationError(f"{path.name} : migration déjà appliquée mais modifiée")
    return waiting


@contextmanager
def advisory_lock(conn: psycopg.Connection) -> Iterator[None]:
    conn.execute("select pg_advisory_lock(%s)", (LOCK_KEY,))
    try:
        yield
    finally:
        conn.execute("select pg_advisory_unlock(%s)", (LOCK_KEY,))


def _apply_one(conn: psycopg.Connection, path: Path) -> None:
    sql, checksum = read_migration(path)
    try:
        with conn.transaction():
            conn.execute(sql)  # type: ignore[arg-type]
            conn.execute(
                "insert into schema_migrations (version, checksum) values (%s, %s)",
                (path.stem, checksum),
            )
    except psycopg.Error as exc:
        raise MigrationError(f"{path.name} : {exc}") from exc


def migrate(conn: psycopg.Connection, directory: Path) -> list[str]:
    """Applique les migrations en attente et renvoie leurs versions."""
    applied: list[str] = []
    with advisory_lock(conn):
        conn.execute(_CREATE_TABLE)
        conn.execute(_ADD_CHECKSUM)
        for path in pending(conn, directory):
            log.info("migration %s", path.stem)
            _apply_one(conn, path)
            applied.append(path.stem)
    return applied
