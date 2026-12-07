"""Connexion à Postgres (psycopg 3)."""

from __future__ import annotations

import psycopg


def connect(database_url: str, **kwargs: str) -> psycopg.Connection:
    """Ouvre une connexion en autocommit : les transactions sont explicites."""
    return psycopg.connect(database_url, autocommit=True, connect_timeout=10, **kwargs)
