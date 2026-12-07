"""Ingestion Miniflux -> table articles, par lots, avec curseur transactionnel."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import psycopg

from kalivigie_worker.articles import ArticleIn, insert_article
from kalivigie_worker.canon import canonical_url

log = logging.getLogger(__name__)

CURSEUR = "miniflux_curseur"
TAILLE_LOT = 100
MAX_LOTS = 50
RECOUVREMENT = 200  # relecture sous le curseur : la déduplication la rend gratuite
AGE_MAX_PREMIER_PASSAGE = timedelta(days=30)


class EntriesSource(Protocol):
    def entries(self, after_entry_id: int, limit: int = 100) -> list[dict[str, Any]]: ...


@dataclass
class IngestReport:
    lues: int = 0
    inserees: int = 0
    doublons_url: int = 0
    ecartees: int = 0
    flux_inconnus: int = 0
    invalides: int = 0
    trop_anciennes: int = 0


# résultat d'une entrée -> champ du rapport
_COMPTEURS = {
    "insere": "inserees",
    "ecarte": "ecartees",
    "doublon_url": "doublons_url",
    "flux_inconnu": "flux_inconnus",
    "trop_ancienne": "trop_anciennes",
}


def _read_cursor(conn: psycopg.Connection) -> int:
    row = conn.execute("select valeur from worker_state where cle = %s", (CURSEUR,)).fetchone()
    return int(row[0].get("after", 0)) if row else 0


def _write_cursor(conn: psycopg.Connection, after: int) -> None:
    conn.execute(
        "insert into worker_state (cle, valeur) values (%s, %s::jsonb) "
        "on conflict (cle) do update set valeur = excluded.valeur, maj_le = now()",
        (CURSEUR, json.dumps({"after": after})),
    )


def _parse_date(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _is_older(date: datetime | None, cutoff: datetime | None) -> bool:
    if date is None or cutoff is None:
        return False
    return (date if date.tzinfo else date.replace(tzinfo=UTC)) < cutoff


@dataclass
class _Source:
    id: int
    langue: str | None


class _SourceLookup:
    """Correspondance entrée Miniflux -> source, mémorisée le temps d'un passage."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn
        self._cache: dict[int, _Source | None] = {}
        self._pending: dict[str, _Source] | None = None  # sources sans flux Miniflux, par URL

    def get(self, entry: dict[str, Any]) -> tuple[int, _Source] | None:
        feed_id = entry.get("feed_id")
        if not isinstance(feed_id, int):
            return None
        if feed_id not in self._cache:
            self._cache[feed_id] = self._by_feed_id(feed_id) or self._attach(feed_id, entry)
        found = self._cache[feed_id]
        return (feed_id, found) if found else None

    def _by_feed_id(self, feed_id: int) -> _Source | None:
        row = self._conn.execute(
            "select id, langue from sources where miniflux_feed_id = %s", (feed_id,)
        ).fetchone()
        return _Source(row[0], row[1]) if row else None

    def _load_pending(self) -> dict[str, _Source]:
        rows = self._conn.execute(
            "select id, url, langue from sources where miniflux_feed_id is null and type = 'rss'"
        ).fetchall()
        pending: dict[str, _Source] = {}
        for source_id, url, langue in rows:
            try:
                pending[canonical_url(url)] = _Source(source_id, langue)
            except ValueError:
                continue
        return pending

    def _attach(self, feed_id: int, entry: dict[str, Any]) -> _Source | None:
        """Rattachement tardif : feed_url ou site_url de l'entrée == sources.url."""
        feed = entry.get("feed")
        if not isinstance(feed, dict):
            return None
        if self._pending is None:
            self._pending = self._load_pending()
        for key in ("feed_url", "site_url"):
            try:
                url = canonical_url(str(feed.get(key) or ""))
            except ValueError:
                continue
            source = self._pending.get(url)
            if source:
                self._conn.execute(
                    "update sources set miniflux_feed_id = %s where id = %s",
                    (feed_id, source.id),
                )
                del self._pending[url]
                log.info("source %s rattachée au flux Miniflux %s", source.id, feed_id)
                return source
        return None


def _to_article(entry: dict[str, Any], source: _Source) -> ArticleIn:
    return ArticleIn(
        source_id=source.id,
        url=str(entry.get("url") or ""),
        titre=str(entry.get("title") or ""),
        contenu=str(entry.get("content") or ""),
        publie_le=_parse_date(entry.get("published_at")),
        miniflux_entry_id=entry["id"],
        langue=source.langue,
    )


class _Pass:
    """État d'un passage : connexion, correspondance des sources, rapport, date limite."""

    def __init__(self, conn: psycopg.Connection, cutoff: datetime | None) -> None:
        self.conn = conn
        self.sources = _SourceLookup(conn)
        self.report = IngestReport()
        self.cutoff = cutoff

    def _process(self, entry: dict[str, Any]) -> str:
        article_date = _parse_date(entry.get("published_at"))
        if _is_older(article_date, self.cutoff):
            return "trop_ancienne"
        found = self.sources.get(entry)
        if found is None:
            return "flux_inconnu"
        return insert_article(self.conn, _to_article(entry, found[1]))

    def entry(self, entry: dict[str, Any]) -> None:
        """Une entrée fautive est comptée invalide sans bloquer le lot (point de sauvegarde)."""
        try:
            with self.conn.transaction():
                outcome = self._process(entry)
        except (psycopg.Error, ValueError) as exc:
            log.warning("entrée Miniflux %s invalide : %s", entry.get("id"), exc)
            self.report.invalides += 1
            return
        field = _COMPTEURS[outcome]
        setattr(self.report, field, getattr(self.report, field) + 1)

    def batch(self, batch: list[dict[str, Any]], cursor: int) -> int:
        """Insère un lot et avance le curseur dans la même transaction ; renvoie le curseur."""
        ids = [e["id"] for e in batch if isinstance(e.get("id"), int)]
        self.report.invalides += len(batch) - len(ids)
        with self.conn.transaction():
            for entry in batch:
                if isinstance(entry.get("id"), int):
                    self.entry(entry)
            cursor = max([cursor, *ids])
            if ids:
                _write_cursor(self.conn, cursor)
        return cursor


def _first_batch(
    conn: psycopg.Connection, client: EntriesSource, cursor: int
) -> tuple[list[dict[str, Any]], int, int]:
    """Premier lot : (lot, position de lecture, curseur) ; curseur remis à 0 s'il est trop haut."""
    pos = max(cursor - RECOUVREMENT, 0)
    batch = client.entries(pos, TAILLE_LOT)
    if batch or cursor == 0:
        return batch, pos, cursor
    log.warning("curseur Miniflux %s au-dessus de toutes les entrées : remis à 0", cursor)
    _write_cursor(conn, 0)
    return client.entries(0, TAILLE_LOT), 0, 0


def ingest_miniflux(conn: psycopg.Connection, client: EntriesSource) -> IngestReport:
    """Lit les entrées Miniflux après le curseur (avec recouvrement), lot par lot."""
    cursor = _read_cursor(conn)
    batch, pos, cursor = _first_batch(conn, client, cursor)
    cutoff = None if cursor else datetime.now(UTC) - AGE_MAX_PREMIER_PASSAGE
    run = _Pass(conn, cutoff)
    for _ in range(MAX_LOTS):
        if not batch:
            break
        run.report.lues += len(batch)
        cursor = run.batch(batch, cursor)
        ids = [e["id"] for e in batch if isinstance(e.get("id"), int)]
        if max(ids, default=0) <= pos:  # aucun id exploitable : pas de relecture du même lot
            break
        pos = max(ids)
        batch = client.entries(pos, TAILLE_LOT)
    else:
        log.warning(
            "ingestion Miniflux : limite de %s lots atteinte, suite au prochain passage", MAX_LOTS
        )
    log.info("ingestion Miniflux : %s", run.report)
    return run.report
