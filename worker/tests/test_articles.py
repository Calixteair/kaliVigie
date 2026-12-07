from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from kalivigie_worker import migrations
from kalivigie_worker.articles import ArticleIn, insert_article

REAL_MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"
LONG = "<p>Un texte assez long pour dépasser le seuil de deux cents caractères.</p>" * 5


@pytest.fixture
def db(conn: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """Schéma jetable avec les vraies migrations et une source."""
    schema = conn.execute("select current_schema()").fetchone()[0]  # type: ignore[index]
    conn.execute("create extension if not exists vector schema public")
    conn.execute(f"set search_path = {schema}, public")
    migrations.migrate(conn, REAL_MIGRATIONS)
    conn.execute(
        "insert into sources (url, nom, niveau, miniflux_feed_id) values "
        "('https://s.example/feed', 'S', 'officiel', 7), ('https://t.example/feed', 'T', 'blog', 8)"
    )
    yield conn


def _source(db: psycopg.Connection, feed: int = 7) -> int:
    return db.execute("select id from sources where miniflux_feed_id = %s", (feed,)).fetchone()[0]  # type: ignore[index]


def _article(db: psycopg.Connection, url: str = "https://a.example/1", **kw: object) -> ArticleIn:
    base: dict[str, object] = {
        "source_id": _source(db),
        "url": url,
        "titre": "Titre",
        "contenu": LONG,
        "publie_le": datetime(2026, 1, 2, tzinfo=UTC),
    }
    return ArticleIn(**(base | kw))  # type: ignore[arg-type]


def _row(db: psycopg.Connection, url: str) -> tuple:
    return db.execute(
        "select titre, contenu, statut::text, miniflux_entry_id, langue "
        "from articles where url = %s",
        (url,),
    ).fetchone()  # type: ignore[return-value]


def test_insertion_nouvelle(db: psycopg.Connection) -> None:
    assert insert_article(db, _article(db, miniflux_entry_id=5, langue="fr")) == "insere"
    titre, contenu, statut, entry, langue = _row(db, "https://a.example/1")
    assert (titre, statut, entry, langue) == ("Titre", "nouveau", 5, "fr")
    assert "<p>" not in contenu


def test_url_canonisee_et_doublon(db: psycopg.Connection) -> None:
    assert insert_article(db, _article(db, "https://A.example/1/?utm_source=x#f")) == "insere"
    assert insert_article(db, _article(db, "https://a.example/1", titre="Autre")) == "doublon_url"
    assert db.execute("select count(*) from articles").fetchone() == (1,)
    assert _row(db, "https://a.example/1")[0] == "Titre"


def test_meme_empreinte_ecarte(db: psycopg.Connection) -> None:
    assert insert_article(db, _article(db, "https://a.example/1")) == "insere"
    autre = _article(db, "https://b.example/2", source_id=_source(db, 8))
    assert insert_article(db, autre) == "ecarte"
    assert _row(db, "https://b.example/2")[2] == "ecarte"


def test_textes_courts_non_fusionnes(db: psycopg.Connection) -> None:
    assert insert_article(db, _article(db, "https://a.example/1", contenu="")) == "insere"
    assert insert_article(db, _article(db, "https://a.example/2", contenu="")) == "insere"
    assert _row(db, "https://a.example/2")[2] == "nouveau"


def test_titre_vide_tire_du_texte(db: psycopg.Connection) -> None:
    insert_article(db, _article(db, titre="  ", contenu="<p>Premier paragraphe</p><p>Suite</p>"))
    assert _row(db, "https://a.example/1")[0] == "Premier paragraphe Suite"


def test_titre_vide_texte_long_tronque_a_80(db: psycopg.Connection) -> None:
    insert_article(db, _article(db, titre=""))
    assert len(_row(db, "https://a.example/1")[0]) <= 80


def test_titre_vide_sans_texte_prend_l_url(db: psycopg.Connection) -> None:
    insert_article(db, _article(db, "https://A.example/x/", titre="", contenu=""))
    assert _row(db, "https://a.example/x")[0] == "https://a.example/x"


def test_html_false_garde_le_texte(db: psycopg.Connection) -> None:
    insert_article(db, _article(db, contenu="a <b> c", html=False))
    assert _row(db, "https://a.example/1")[1] == "a <b> c"


def test_meme_entree_miniflux_est_un_doublon(db: psycopg.Connection) -> None:
    insert_article(db, _article(db, "https://a.example/1", miniflux_entry_id=9))
    changee = _article(db, "https://a.example/changee", miniflux_entry_id=9)
    assert insert_article(db, changee) == "doublon_url"


def test_url_invalide(db: psycopg.Connection) -> None:
    with pytest.raises(ValueError):
        insert_article(db, _article(db, "pas une url"))


def test_url_origine_conservee(db: psycopg.Connection) -> None:
    brut = "https://A.example/1/?utm_source=x&b=2"
    assert insert_article(db, _article(db, brut)) == "insere"
    assert db.execute("select url, url_origine from articles").fetchone() == (
        "https://a.example/1?b=2",
        brut,
    )


def test_entree_miniflux_en_conflit_sans_exception(db: psycopg.Connection) -> None:
    insert_article(db, _article(db, "https://a.example/1", miniflux_entry_id=9))
    assert insert_article(db, _article(db, "https://a.example/2", miniflux_entry_id=9)) == (
        "doublon_url"
    )
    # la connexion reste utilisable et rien n'a été ajouté
    assert db.execute("select count(*) from articles").fetchone() == (1,)


def test_url_trop_longue(db: psycopg.Connection) -> None:
    with pytest.raises(ValueError):
        insert_article(db, _article(db, "https://a.example/" + "x" * 2500))
