from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest

from kalivigie_worker import ingest, migrations
from kalivigie_worker.ingest import ingest_miniflux

REAL_MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"
LONG = "Un texte assez long pour dépasser le seuil de deux cents caractères. " * 5


class FakeClient:
    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.data = sorted(entries, key=lambda e: e["id"])
        self.calls: list[int] = []

    def entries(self, after_entry_id: int, limit: int = 100) -> list[dict[str, Any]]:
        self.calls.append(after_entry_id)
        return [e for e in self.data if e["id"] > after_entry_id][:limit]


def entry(i: int, feed: int = 7, **kw: Any) -> dict[str, Any]:
    base = {
        "id": i,
        "feed_id": feed,
        "url": f"https://a.example/{i}",
        "title": f"Titre {i}",
        "content": f"<p>{LONG} numéro {i}</p>",
        "published_at": datetime.now(UTC).isoformat(),
    }
    return base | kw


@pytest.fixture
def db(conn: psycopg.Connection) -> Iterator[psycopg.Connection]:
    schema = conn.execute("select current_schema()").fetchone()[0]  # type: ignore[index]
    conn.execute("create extension if not exists vector schema public")
    conn.execute(f"set search_path = {schema}, public")
    migrations.migrate(conn, REAL_MIGRATIONS)
    conn.execute(
        "insert into sources (url, nom, niveau, miniflux_feed_id) "
        "values ('https://s.example/feed', 'S', 'officiel', 7)"
    )
    yield conn


def _count(db: psycopg.Connection) -> int:
    return db.execute("select count(*) from articles").fetchone()[0]  # type: ignore[index]


def _cursor(db: psycopg.Connection) -> int | None:
    row = db.execute("select valeur from worker_state where cle = 'miniflux_curseur'").fetchone()
    return row[0]["after"] if row else None


def test_ingestion_simple(db: psycopg.Connection) -> None:
    report = ingest_miniflux(db, FakeClient([entry(1), entry(2)]))
    assert (report.lues, report.inserees) == (2, 2)
    assert _count(db) == 2
    assert _cursor(db) == 2


def test_reprise_au_curseur(db: psycopg.Connection) -> None:
    ingest_miniflux(db, FakeClient([entry(1), entry(2)]))
    client = FakeClient([entry(1), entry(2), entry(3)])
    report = ingest_miniflux(db, client)
    assert client.calls[0] == 0  # recouvrement de 200 sous le curseur
    assert (report.lues, report.inserees, report.doublons_url) == (3, 1, 2)
    assert _cursor(db) == 3


def test_idempotence_curseur_remis_a_zero(db: psycopg.Connection) -> None:
    client = FakeClient([entry(1), entry(2)])
    ingest_miniflux(db, client)
    db.execute("delete from worker_state")
    report = ingest_miniflux(db, client)
    assert (report.inserees, report.doublons_url) == (0, 2)
    assert _count(db) == 2


def test_lots_multiples(db: psycopg.Connection) -> None:
    client = FakeClient([entry(i) for i in range(1, 251)])
    report = ingest_miniflux(db, client)
    assert report.inserees == 250
    assert client.calls == [0, 100, 200, 250]


def test_limite_de_lots(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ingest, "MAX_LOTS", 2)
    monkeypatch.setattr(ingest, "TAILLE_LOT", 3)
    report = ingest_miniflux(db, FakeClient([entry(i) for i in range(1, 11)]))
    assert report.inserees == 6
    assert _cursor(db) == 6


def test_flux_inconnu(db: psycopg.Connection) -> None:
    report = ingest_miniflux(db, FakeClient([entry(1, feed=99), entry(2)]))
    assert (report.flux_inconnus, report.inserees) == (1, 1)
    assert _cursor(db) == 2


def test_entrees_invalides(db: psycopg.Connection) -> None:
    entries = [entry(1, url=""), entry(2, url="pas une url"), entry(3, url=None), entry(4)]
    report = ingest_miniflux(db, FakeClient(entries))
    assert (report.invalides, report.inserees) == (3, 1)
    assert _cursor(db) == 4


def test_doublon_et_ecarte(db: psycopg.Connection) -> None:
    same_text = entry(2, url="https://a.example/autre", title="Titre 1")
    same_text["content"] = entry(1)["content"]
    report = ingest_miniflux(db, FakeClient([entry(1), entry(1, id=3), same_text]))
    assert (report.inserees, report.doublons_url, report.ecartees) == (1, 1, 1)


def test_entree_fautive_ne_bloque_pas_le_lot(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    ingest_miniflux(db, FakeClient([entry(1)]))
    real = ingest.insert_article

    def boom(conn: psycopg.Connection, a: Any) -> Any:
        if a.miniflux_entry_id == 3:
            conn.execute("select 1/0")  # erreur SQL réelle dans le point de sauvegarde
        return real(conn, a)

    monkeypatch.setattr(ingest, "insert_article", boom)
    report = ingest_miniflux(db, FakeClient([entry(1), entry(2), entry(3), entry(4)]))
    assert (report.inserees, report.invalides) == (2, 1)
    assert _count(db) == 3
    assert _cursor(db) == 4


def test_recouvrement_relit_sous_le_curseur(db: psycopg.Connection) -> None:
    ingest_miniflux(db, FakeClient([entry(i) for i in range(1, 301)]))
    client = FakeClient([entry(i) for i in range(1, 301)])
    ingest_miniflux(db, client)
    assert client.calls[0] == 100
    # entrée validée dans le désordre, sous le curseur mais dans la fenêtre
    db.execute("delete from articles where miniflux_entry_id = 250")
    report = ingest_miniflux(db, FakeClient([entry(i) for i in range(1, 301)]))
    assert report.inserees == 1
    assert _cursor(db) == 300


def test_premier_passage_ignore_les_entrees_anciennes(db: psycopg.Connection) -> None:
    ancien = entry(1, published_at="2020-01-01T00:00:00+00:00")
    recent = entry(2, published_at=datetime.now(UTC).isoformat())
    report = ingest_miniflux(db, FakeClient([ancien, recent]))
    assert (report.trop_anciennes, report.inserees) == (1, 1)
    assert _cursor(db) == 2


def test_passages_suivants_gardent_les_anciennes(db: psycopg.Connection) -> None:
    ingest_miniflux(db, FakeClient([entry(1)]))
    ancien = entry(2, published_at="2020-01-01T00:00:00+00:00")
    report = ingest_miniflux(db, FakeClient([entry(1), ancien]))
    assert (report.trop_anciennes, report.inserees) == (0, 1)


def test_curseur_trop_haut_remis_a_zero(db: psycopg.Connection) -> None:
    db.execute(
        "insert into worker_state (cle, valeur) values ('miniflux_curseur', '{\"after\": 5000}')"
    )
    report = ingest_miniflux(db, FakeClient([entry(1), entry(2)]))
    assert report.inserees == 2
    assert _cursor(db) == 2


def test_curseur_trop_haut_miniflux_vide(db: psycopg.Connection) -> None:
    db.execute(
        "insert into worker_state (cle, valeur) values ('miniflux_curseur', '{\"after\": 50}')"
    )
    ingest_miniflux(db, FakeClient([]))
    assert _cursor(db) == 0


def test_langue_de_la_source(db: psycopg.Connection) -> None:
    db.execute("update sources set langue = 'en'")
    ingest_miniflux(db, FakeClient([entry(1)]))
    assert db.execute("select langue from articles").fetchone() == ("en",)


def _feed(url: str, site: str = "https://site.example/") -> dict[str, Any]:
    return {"feed_url": url, "site_url": site}


def test_rattachement_tardif_par_feed_url(db: psycopg.Connection) -> None:
    db.execute(
        "insert into sources (url, nom, niveau, langue) "
        "values ('https://N.example/rss/', 'N', 'blog', 'de')"
    )
    e = entry(1, feed_id=42) | {"feed": _feed("https://n.example/rss?utm_source=x")}
    report = ingest_miniflux(db, FakeClient([e]))
    assert (report.inserees, report.flux_inconnus) == (1, 0)
    assert db.execute("select miniflux_feed_id from sources where nom = 'N'").fetchone() == (42,)
    assert db.execute("select langue from articles").fetchone() == ("de",)


def test_rattachement_tardif_par_site_url(db: psycopg.Connection) -> None:
    db.execute("insert into sources (url, nom, niveau) values ('https://n.example/', 'N', 'blog')")
    e = entry(1, feed_id=42) | {"feed": _feed("https://autre.example/rss", "https://n.example")}
    assert ingest_miniflux(db, FakeClient([e])).inserees == 1


def test_flux_inconnu_sans_correspondance(db: psycopg.Connection) -> None:
    e = entry(1, feed_id=42) | {"feed": _feed("https://rien.example/rss")}
    assert ingest_miniflux(db, FakeClient([e])).flux_inconnus == 1


def test_date_illisible(db: psycopg.Connection) -> None:
    ingest_miniflux(db, FakeClient([entry(1, published_at="hier")]))
    assert db.execute("select publie_le from articles").fetchone() == (None,)


def test_aucune_entree(db: psycopg.Connection) -> None:
    report = ingest_miniflux(db, FakeClient([]))
    assert report.lues == 0
    assert _cursor(db) is None
