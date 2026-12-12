"""Doublures et données communes aux tests de la diffusion (P5)."""

from __future__ import annotations

import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
import psycopg
from psycopg import sql

from kalivigie_worker.config import Config
from kalivigie_worker.diffusion.envois import Moyens

PARIS_7H = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)  # 7 h à Paris (UTC+1 en décembre)
APRES_7H = datetime(2026, 12, 12, 6, 30, tzinfo=UTC)
AVANT_7H = datetime(2026, 12, 12, 5, 30, tzinfo=UTC)
HIER = datetime(2026, 12, 11, 20, 0, tzinfo=UTC)


def config(**kw: Any) -> Config:
    base: dict[str, Any] = {
        "database_url": "x",
        "migrations_dir": Path("."),
        "origine_app": "https://vigie.test",
        "smtp_host": "smtp.test",
        "smtp_port": 587,
        "smtp_user": "vigie",
        "smtp_password": "pw-" + "test",
        "mail_from": "vigie@exemple.test",
        "ntfy_url": "https://ntfy.test",
    }
    return Config(**{**base, **kw})


class FauxSmtp:
    """Remplace `smtplib.SMTP` : garde les messages et l'ordre des appels, peut tomber en panne."""

    def __init__(self) -> None:
        self.messages: list[EmailMessage] = []
        self.appels: list[str] = []
        self.panne = False

    def __call__(self, host: str, port: int, timeout: float) -> FauxSmtp:
        if self.panne:
            raise smtplib.SMTPConnectError(421, "indisponible")
        self.appels.append(f"connect {host}:{port} timeout={timeout:g}")
        return self

    def __enter__(self) -> FauxSmtp:
        return self

    def __exit__(self, *_a: object) -> None:
        self.appels.append("quit")

    def starttls(self, context: object = None) -> None:
        self.appels.append("starttls")

    def login(self, user: str, password: str) -> None:
        self.appels.append("login")

    def send_message(self, msg: EmailMessage) -> None:
        self.appels.append("send")
        self.messages.append(msg)


class FauxNtfy:
    """Transport HTTP simulé : garde les requêtes, peut répondre 503."""

    def __init__(self) -> None:
        self.requetes: list[httpx.Request] = []
        self.statut = 200

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.requetes.append(requete)
        return httpx.Response(self.statut, json={})

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self))


def moyens(smtp: FauxSmtp, ntfy: FauxNtfy) -> Moyens:
    return Moyens(smtp=smtp, http=ntfy.client())


def _inserer(db: psycopg.Connection, table: str, cols: dict[str, Any]) -> psycopg.Cursor:
    requete = sql.SQL("insert into {} ({}) values ({}) returning id").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, cols)),
        sql.SQL(", ").join(sql.Placeholder() * len(cols)),
    )
    return db.execute(requete, list(cols.values()))


def pack(db: psycopg.Connection, pack_id: str, nom: str) -> None:
    db.execute("insert into packs (id, nom, definition) values (%s, %s, '{}')", (pack_id, nom))


def utilisateur(db: psycopg.Connection, nom: str, **colonnes: Any) -> int:
    cols = {"oidc_sub": nom, "email": f"{nom}@exemple.test", **colonnes}
    row = _inserer(db, "users", cols)
    return row.fetchone()[0]  # type: ignore[index]


def niveau(
    db: psycopg.Connection, user: int, pack_id: str, niveau_: str, actif: bool = True
) -> None:
    db.execute(
        "insert into user_packs (user_id, pack_id, niveau, actif) values (%s, %s, %s, %s)",
        (user, pack_id, niveau_, actif),
    )


def sujet(
    db: psycopg.Connection,
    titre: str,
    domaines: list[str],
    importance: float = 0.5,
    *,
    nouveau_le: datetime = APRES_7H,
    **colonnes: Any,
) -> int:
    """Sujet actif avec un événement « nouveau » à `nouveau_le`."""
    cols = {"titre": titre, "domaines": domaines, "importance": importance, **colonnes}
    row = _inserer(db, "sujets", cols)
    sid: int = row.fetchone()[0]  # type: ignore[index]
    db.execute(
        "insert into evenements_sujet (sujet_id, type, description, cree_le)"
        " values (%s, 'nouveau', 'x', %s)",
        (sid, nouveau_le),
    )
    return sid


def notifications(db: psycopg.Connection, type_: str | None = None) -> list[tuple]:
    return db.execute(
        "select user_id, sujet_id, canal::text, type::text from notifications"
        " where %s::text is null or type::text = %s order by id",
        (type_, type_),
    ).fetchall()
