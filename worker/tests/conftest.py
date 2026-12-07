import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

from kalivigie_worker.db import connect


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    """Connexion dont le search_path pointe sur un schéma jetable."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL absente : tests base de données sautés")
    schema = f"kv_test_{uuid.uuid4().hex[:8]}"
    admin = connect(url)
    admin.execute(f"create schema {schema}")
    c = connect(url, options=f"-c search_path={schema}")
    try:
        yield c
    finally:
        c.close()
        admin.execute(f"drop schema {schema} cascade")
        admin.close()


@pytest.fixture
def mig_dir(tmp_path: Path) -> Path:
    d = tmp_path / "migrations"
    d.mkdir()
    (d / "0002_b.sql").write_text("create table b (id int);")
    (d / "0001_a.sql").write_text("create table a (id int);\ninsert into a values (1);")
    (d / "notes.txt").write_text("ignoré")
    return d
