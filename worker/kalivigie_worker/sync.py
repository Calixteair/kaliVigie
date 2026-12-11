"""Synchronisation des packs YAML vers la base, puis vers Miniflux."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import psycopg
from psycopg.types.json import Jsonb

from .miniflux import MinifluxClient, MinifluxError
from .packs import Pack, SourceDef

log = logging.getLogger(__name__)


@dataclass
class SyncReport:
    packs: int = 0
    sources_creees: int = 0
    sources_maj: int = 0
    sources_desactivees: int = 0
    flux_crees: int = 0
    flux_rattaches: int = 0
    flux_desactives: int = 0
    erreurs: list[str] = field(default_factory=list)

    def erreur(self, message: str) -> None:
        log.warning("synchronisation : %s", message)
        self.erreurs.append(message)


def _definitions(packs: list[Pack]) -> dict[str, SourceDef]:
    """Une définition par URL (les packs partageant une URL sont cohérents, cf. le chargeur)."""
    return {s.url: s for pack in packs for s in pack.sources}


def _valeurs(s: SourceDef) -> tuple[Any, ...]:
    kind = "connecteur" if s.connecteur else "rss"
    return (s.nom, s.niveau, s.primaire, s.origine, s.langue, kind, s.connecteur, True, s.groupe)


def _sources_existantes(
    conn: psycopg.Connection, urls: list[str]
) -> dict[str, tuple[int, tuple[Any, ...]]]:
    rows = conn.execute(
        "select url, id, nom, niveau::text, primaire, origine, langue, type::text, connecteur,"
        " actif, groupe from sources where url = any(%s)",
        (urls,),
    ).fetchall()
    return {r[0]: (r[1], tuple(r[2:])) for r in rows}


def _inserer_source(conn: psycopg.Connection, url: str, values: tuple[Any, ...]) -> int:
    row = conn.execute(
        "insert into sources (url, nom, niveau, primaire, origine, langue, type, connecteur, actif,"
        " groupe) values (%s, %s, %s::niveau_source, %s, %s, %s, %s::type_source, %s, %s, %s)"
        " returning id",
        (url, *values),
    ).fetchone()
    return row[0]


def _modifier_source(conn: psycopg.Connection, source_id: int, values: tuple[Any, ...]) -> None:
    conn.execute(
        "update sources set nom=%s, niveau=%s::niveau_source, primaire=%s, origine=%s, langue=%s,"
        " type=%s::type_source, connecteur=%s, actif=%s, groupe=%s where id=%s",
        (*values, source_id),
    )


def _upsert_sources(
    conn: psycopg.Connection, wanted: dict[str, SourceDef], report: SyncReport
) -> dict[str, int]:
    """Crée ou met à jour les sources (par URL) ; renvoie url -> id."""
    existing = _sources_existantes(conn, list(wanted))
    ids: dict[str, int] = {}
    for url, source in wanted.items():
        values = _valeurs(source)
        if url not in existing:
            ids[url] = _inserer_source(conn, url, values)
            report.sources_creees += 1
            continue
        ids[url], current = existing[url]
        if current != values:
            _modifier_source(conn, ids[url], values)
            report.sources_maj += 1
    return ids


def _sync_pack_sources(conn: psycopg.Connection, pack: Pack, ids: dict[str, int]) -> None:
    wanted = [ids[s.url] for s in pack.sources]
    conn.execute(
        "delete from pack_sources where pack_id = %s and source_id <> all(%s)", (pack.id, wanted)
    )
    conn.execute(
        "insert into pack_sources (pack_id, source_id) select %s, unnest(%s::bigint[])"
        " on conflict do nothing",
        (pack.id, wanted),
    )


def _sync_database(conn: psycopg.Connection, packs: list[Pack], report: SyncReport) -> None:
    wanted = _definitions(packs)
    with conn.transaction():
        for pack in packs:
            conn.execute(
                "insert into packs (id, nom, version, definition) values (%s, %s, %s, %s)"
                " on conflict (id) do update set nom = excluded.nom, version = excluded.version,"
                " definition = excluded.definition, maj_le = now()",
                (pack.id, pack.nom, pack.version, Jsonb(pack.brut)),
            )
        ids = _upsert_sources(conn, wanted, report)
        for pack in packs:
            _sync_pack_sources(conn, pack, ids)
        cur = conn.execute(
            "update sources set actif = false where actif and url <> all(%s)", (list(wanted),)
        )
        report.sources_desactivees = cur.rowcount


Row = tuple[int, str, int | None, str]  # id, url, miniflux_feed_id, nom


def _deja_la(exc: MinifluxError) -> bool:
    message = str(exc).lower()
    return "already exists" in message or "duplicat" in message


def _hote(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


class _MinifluxSync:
    """Aligne Miniflux sur la base : catégories, flux actifs, flux à désactiver."""

    def __init__(self, conn: psycopg.Connection, client: MinifluxClient, report: SyncReport):
        self.conn = conn
        self.client = client
        self.report = report
        self.categories = {c["title"]: c["id"] for c in client.categories()}
        self.feeds: dict[str, dict[str, Any]] = {}
        self._read_feeds()
        known = conn.execute("select url, id, miniflux_feed_id from sources").fetchall()
        self.source_urls = {r[0] for r in known}
        self.attached = {r[2]: r[1] for r in known if r[2] is not None}  # id de flux -> source

    def _read_feeds(self) -> None:
        self.feeds = {f["feed_url"]: f for f in self.client.feeds()}

    def category_id(self, pack: Pack) -> int:
        if pack.nom not in self.categories:
            self.categories[pack.nom] = self.client.create_category(pack.nom)["id"]
        return self.categories[pack.nom]

    def _find_feed(self, source_id: int, url: str, feed_id: int | None) -> dict[str, Any] | None:
        """Par URL d'abord ; par id seulement si l'URL du flux n'est celle d'aucune autre source
        (base Miniflux réinitialisée : les ids sont réattribués)."""
        if url in self.feeds:
            return self.feeds[url]
        feed = next((f for f in self.feeds.values() if f["id"] == feed_id), None)
        libre = feed is not None and feed["feed_url"] not in self.source_urls
        if feed and libre and self.attached.get(feed["id"], source_id) == source_id:
            return feed
        return None

    def _orphan_candidates(self, row: Row, category_id: int) -> list[dict[str, Any]]:
        """Flux Miniflux non rattachés, enregistrés sous une autre URL que celle du pack."""
        libres = [
            f
            for f in self.feeds.values()
            if f["id"] not in self.attached and f["feed_url"] not in self.source_urls
        ]
        titre = row[3].strip().casefold()
        par_titre = [
            f
            for f in libres
            if (f.get("category") or {}).get("id") == category_id
            and str(f.get("title", "")).strip().casefold() == titre
        ]
        if len(par_titre) == 1:
            return par_titre
        return [f for f in libres if _hote(f.get("site_url") or "") == _hote(row[1])]

    def _adopt_orphan(
        self, row: Row, category_id: int, exc: MinifluxError
    ) -> dict[str, Any] | None:
        candidats = self._orphan_candidates(row, category_id)
        if len(candidats) == 1:
            feed = candidats[0]
            log.info(
                "flux %s rattaché à %s (URL différente dans Miniflux)", row[1], feed["feed_url"]
            )
            self.report.flux_rattaches += 1
            return feed
        autres = ", ".join(f["feed_url"] for f in candidats) or "aucun flux correspondant trouvé"
        self.report.erreur(
            f"flux déjà connu de Miniflux sous une autre URL, rattachement impossible : "
            f"URL du pack {row[1]} ; URL dans Miniflux : {autres} ({exc})"
        )
        return None

    def _create(self, row: Row, category_id: int) -> dict[str, Any] | None:
        url = row[1]
        try:
            feed_id = self.client.create_feed(url, category_id, crawler=True)
        except MinifluxError as exc:
            self._read_feeds()  # dépassement de délai ou course : le flux existe peut-être
            if url in self.feeds:
                self.report.flux_rattaches += 1
                return self.feeds[url]
            if _deja_la(exc):
                return self._adopt_orphan(row, category_id, exc)
            self.report.erreur(f"flux refusé par Miniflux ({url}) : {exc}")
            return None
        self.report.flux_crees += 1
        feed = {"id": feed_id, "feed_url": url, "disabled": False, "category": {"id": category_id}}
        self.feeds[url] = feed
        return feed

    def _align(self, feed: dict[str, Any], category_id: int) -> None:
        champs: dict[str, Any] = {}
        if feed.get("disabled"):
            champs["disabled"] = False
        if (feed.get("category") or {}).get("id") != category_id:
            champs["category_id"] = category_id
        if champs:
            self.client.update_feed(feed["id"], **champs)

    def _attach(self, source_id: int, feed_id: int) -> None:
        """Le flux est à cette source : on libère l'id s'il restait attribué à une autre."""
        self.conn.execute(
            "update sources set miniflux_feed_id = null where miniflux_feed_id = %s and id <> %s",
            (feed_id, source_id),
        )
        self.conn.execute(
            "update sources set miniflux_feed_id = %s where id = %s", (feed_id, source_id)
        )
        self.attached = {k: v for k, v in self.attached.items() if v != source_id}
        self.attached[feed_id] = source_id

    def sync_source(self, row: Row, category_id: int) -> None:
        """Un flux qui échoue est consigné dans le rapport et n'arrête pas les suivants."""
        source_id, url, known_id, _nom = row
        try:
            feed = self._find_feed(source_id, url, known_id)
            if feed is None:
                feed = self._create(row, category_id)
            elif known_id != feed["id"]:
                self.report.flux_rattaches += 1
            if feed is None:
                return
            if known_id != feed["id"]:
                self._attach(source_id, feed["id"])
            self._align(feed, category_id)
        except (MinifluxError, psycopg.errors.UniqueViolation) as exc:
            self.report.erreur(f"flux {url} : {exc}")

    def disable_unused(self) -> None:
        rows = self.conn.execute(
            "select id, url, miniflux_feed_id from sources"
            " where miniflux_feed_id is not null and (not actif or type = 'connecteur')"
        ).fetchall()
        for source_id, url, feed_id in rows:
            feed = self._find_feed(source_id, url, feed_id)
            if feed is None or feed.get("disabled"):
                continue
            try:
                self.client.update_feed(feed["id"], disabled=True)
            except MinifluxError as exc:
                self.report.erreur(f"flux {url} : {exc}")
            else:
                self.report.flux_desactives += 1


def _sources_rss(conn: psycopg.Connection, pack: Pack) -> list[Row]:
    return conn.execute(
        "select s.id, s.url, s.miniflux_feed_id, s.nom from sources s"
        " join pack_sources ps on ps.source_id = s.id"
        " where ps.pack_id = %s and s.actif and s.type = 'rss' order by s.id",
        (pack.id,),
    ).fetchall()


def _sync_miniflux(
    conn: psycopg.Connection, packs: list[Pack], client: MinifluxClient, report: SyncReport
) -> None:
    sync = _MinifluxSync(conn, client, report)
    done: set[int] = set()
    for pack in packs:
        category_id = sync.category_id(pack)
        for row in _sources_rss(conn, pack):
            if row[0] not in done:  # source partagée : rattachée à la catégorie du premier pack
                done.add(row[0])
                sync.sync_source(row, category_id)
    sync.disable_unused()


def sync_packs(
    conn: psycopg.Connection, packs: list[Pack], client: MinifluxClient | None
) -> SyncReport:
    """Aligne la base (une transaction) puis Miniflux sur les packs ; idempotent.

    Une erreur de Miniflux est consignée dans le rapport et n'annule pas la partie base.
    """
    report = SyncReport(packs=len(packs))
    if not packs:
        report.erreur("aucun pack à synchroniser, rien n'est modifié")
        return report
    _sync_database(conn, packs, report)
    if client is not None:
        try:
            _sync_miniflux(conn, packs, client, report)
        except MinifluxError as exc:
            report.erreur(f"Miniflux : {exc}")
    log.info("synchronisation des packs : %s", report)
    return report
