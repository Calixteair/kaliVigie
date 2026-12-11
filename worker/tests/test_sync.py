import json
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest

from kalivigie_worker import migrations
from kalivigie_worker.miniflux import MinifluxClient
from kalivigie_worker.packs import Pack, SourceDef
from kalivigie_worker.sync import sync_packs

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"
A, B, C = "https://a.example/feed", "https://b.example/feed", "https://c.example/feed"
KEV = "https://kev.example/kev.json"


@pytest.fixture
def db(conn: psycopg.Connection) -> psycopg.Connection:
    """Schéma jetable avec les vraies migrations ; `vector` vit dans public."""
    row = conn.execute("select current_schema()").fetchone()
    schema = row[0] if row else "public"
    conn.execute("create extension if not exists vector schema public")
    conn.execute(f"set search_path = {schema}, public")
    migrations.migrate(conn, MIGRATIONS)
    return conn


def src(url: str, nom: str = "S", **kw: Any) -> SourceDef:
    return SourceDef(nom=nom, url=url, niveau=kw.pop("niveau", "blog"), **kw)


def make_pack(pack_id: str, *sources: SourceDef, nom: str | None = None) -> Pack:
    return Pack(
        id=pack_id,
        nom=nom or pack_id.title(),
        version=1,
        description="",
        fenetre_jours=14,
        exige_origine=False,
        sources=sources,
        entites={},
        nouveau_si=(),
        urgent_si=None,
        brut={"id": pack_id},
    )


class FakeMiniflux:
    """Miniflux en mémoire derrière un `httpx.MockTransport`."""

    def __init__(
        self,
        refuse: tuple[str, ...] = (),
        duplicated: tuple[str, ...] = (),
        slow: tuple[str, ...] = (),
    ) -> None:
        self.duplicated = duplicated  # URL du pack refusées « duplicated feed » (autre URL réelle)
        self.slow = slow  # URL créées côté Miniflux, mais dont la réponse n'arrive jamais
        self.categories: list[dict[str, Any]] = []
        self.feeds: list[dict[str, Any]] = []
        self.refuse = refuse
        self.calls: list[tuple[str, str]] = []

    def client(self) -> MinifluxClient:
        return MinifluxClient("http://mf", api_key="k", transport=httpx.MockTransport(self.handle))

    def add_feed(
        self,
        url: str,
        category_id: int = 1,
        disabled: bool = False,
        title: str = "",
        site_url: str = "",
    ) -> dict[str, Any]:
        feed = {
            "id": 100 + len(self.feeds),
            "feed_url": url,
            "title": title,
            "site_url": site_url,
            "disabled": disabled,
            "category": {"id": category_id},
        }
        self.feeds.append(feed)
        return feed

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.calls.append((req.method, req.url.path))
        body = json.loads(req.content) if req.content else {}
        route = (req.method, req.url.path)
        if route == ("GET", "/v1/categories"):
            return httpx.Response(200, json=self.categories)
        if route == ("POST", "/v1/categories"):
            cat = {"id": len(self.categories) + 1, "title": body["title"]}
            self.categories.append(cat)
            return httpx.Response(201, json=cat)
        if route == ("GET", "/v1/feeds"):
            return httpx.Response(200, json=self.feeds)
        if route == ("POST", "/v1/feeds"):
            return self.create(body)
        feed = next((f for f in self.feeds if req.url.path == f"/v1/feeds/{f['id']}"), None)
        if req.method == "PUT" and feed:
            feed.update({k: v for k, v in body.items() if k != "category_id"})
            if "category_id" in body:
                feed["category"] = {"id": body["category_id"]}
            return httpx.Response(201, json=feed)
        return httpx.Response(404, json={"error_message": "inconnu"})

    def create(self, body: dict[str, Any]) -> httpx.Response:
        url = body["feed_url"]
        if url in self.refuse:
            return httpx.Response(400, json={"error_message": "invalid feed"})
        if url in self.duplicated:
            return httpx.Response(400, json={"error_message": "duplicated feed"})
        if url in self.slow:
            self.add_feed(url, body["category_id"])
            raise httpx.ReadTimeout("trop lent")
        if any(f["feed_url"] == url for f in self.feeds):
            return httpx.Response(400, json={"error_message": "This feed already exists"})
        return httpx.Response(201, json={"feed_id": self.add_feed(url, body["category_id"])["id"]})


def lignes(db: psycopg.Connection, sql: str) -> list[tuple[Any, ...]]:
    return db.execute(sql).fetchall()


def test_base_seule_et_idempotence(db: psycopg.Connection) -> None:
    packs = [
        make_pack("p1", src(A, "Un"), src(KEV, "KEV", niveau="officiel", connecteur="cisa_kev")),
        make_pack("p2", src(A, "Un")),
    ]
    r1 = sync_packs(db, packs, None)
    assert (r1.packs, r1.sources_creees, r1.sources_maj, r1.sources_desactivees) == (2, 2, 0, 0)
    assert lignes(db, "select id, version from packs order by id") == [("p1", 1), ("p2", 1)]
    assert lignes(db, "select count(*) from pack_sources") == [(3,)]
    kev = db.execute("select type::text, connecteur from sources where url = %s", (KEV,))
    assert kev.fetchall() == [("connecteur", "cisa_kev")]
    r2 = sync_packs(db, packs, None)
    assert (r2.sources_creees, r2.sources_maj, r2.sources_desactivees, r2.erreurs) == (0, 0, 0, [])
    assert lignes(db, "select count(*) from sources") == [(2,)]


def test_mise_a_jour_et_desactivation(db: psycopg.Connection) -> None:
    sync_packs(db, [make_pack("p1", src(A, "Un"), src(B, "Deux"))], None)
    r = sync_packs(db, [make_pack("p1", src(A, "Un bis", niveau="officiel", primaire=True))], None)
    assert (r.sources_maj, r.sources_desactivees) == (1, 1)
    assert lignes(db, "select nom, niveau::text, primaire, actif from sources order by url") == [
        ("Un bis", "officiel", True, True),
        ("Deux", "blog", False, False),
    ]
    assert lignes(db, "select count(*) from pack_sources") == [(1,)]
    # La source revient dans un pack : réactivée, pas dupliquée
    revenu = make_pack("p1", src(A, "Un bis", niveau="officiel", primaire=True), src(B, "Deux"))
    r = sync_packs(db, [revenu], None)
    assert (r.sources_creees, r.sources_maj) == (0, 1)
    assert lignes(db, "select count(*) from sources where actif") == [(2,)]


def test_aucun_pack_ne_touche_a_rien(db: psycopg.Connection) -> None:
    sync_packs(db, [make_pack("p1", src(A))], None)
    r = sync_packs(db, [], None)
    assert r.erreurs
    assert lignes(db, "select actif from sources") == [(True,)]


def test_transaction_unique_en_cas_d_echec(db: psycopg.Connection) -> None:
    bad = make_pack("p1", src(A), src(B, niveau="inconnu"))
    with pytest.raises(psycopg.Error):
        sync_packs(db, [bad], None)
    assert lignes(db, "select count(*) from sources") == [(0,)]
    assert lignes(db, "select count(*) from packs") == [(0,)]


def test_miniflux_cree_categories_et_flux(db: psycopg.Connection) -> None:
    fake = FakeMiniflux()
    packs = [
        make_pack("p1", src(A), src(KEV, connecteur="cisa_kev", niveau="officiel")),
        make_pack("p2", src(A), src(B)),
    ]
    r = sync_packs(db, packs, fake.client())
    assert (r.flux_crees, r.flux_rattaches, r.flux_desactives, r.erreurs) == (2, 0, 0, [])
    assert [c["title"] for c in fake.categories] == ["P1", "P2"]
    assert sorted(f["feed_url"] for f in fake.feeds) == [A, B]  # le connecteur n'y est pas
    assert {f["feed_url"]: f["category"]["id"] for f in fake.feeds} == {A: 1, B: 2}
    ids = dict(lignes(db, "select url, miniflux_feed_id from sources"))
    assert ids[KEV] is None
    assert ids[A] == fake.feeds[0]["id"]
    avant = len(fake.calls)
    r = sync_packs(db, packs, fake.client())
    assert (r.flux_crees, r.flux_rattaches, r.flux_desactives) == (0, 0, 0)
    assert all(m == "GET" for m, _ in fake.calls[avant:])


def test_flux_existant_rattache(db: psycopg.Connection) -> None:
    fake = FakeMiniflux()
    fake.categories.append({"id": 1, "title": "P1"})
    existant = fake.add_feed(A, category_id=1)
    r = sync_packs(db, [make_pack("p1", src(A))], fake.client())
    assert (r.flux_crees, r.flux_rattaches, r.erreurs) == (0, 1, [])
    assert lignes(db, "select miniflux_feed_id from sources") == [(existant["id"],)]


def test_flux_refuse_n_arrete_pas_le_reste(db: psycopg.Connection) -> None:
    fake = FakeMiniflux(refuse=(A,))
    r = sync_packs(db, [make_pack("p1", src(A), src(B), src(C))], fake.client())
    assert r.flux_crees == 2
    assert len(r.erreurs) == 1
    assert A in r.erreurs[0]
    assert lignes(db, "select count(*) from sources where miniflux_feed_id is not null") == [(2,)]
    assert lignes(db, "select count(*) from sources") == [(3,)]


def test_flux_deja_cree_pendant_la_synchro(db: psycopg.Connection) -> None:
    """Miniflux refuse la création (« already exists ») : retrouvé par URL, rattaché."""
    fake = FakeMiniflux()
    client = fake.client()
    reel = client.feeds

    def feeds_vide_une_fois() -> list[dict[str, Any]]:
        client.feeds = reel  # type: ignore[method-assign]
        return []

    fake.add_feed(A, category_id=1)
    client.feeds = feeds_vide_une_fois  # type: ignore[method-assign]
    r = sync_packs(db, [make_pack("p1", src(A))], client)
    assert (r.flux_crees, r.flux_rattaches, r.erreurs) == (0, 1, [])


def test_desactivation_et_reactivation(db: psycopg.Connection) -> None:
    fake = FakeMiniflux()
    deux = [make_pack("p1", src(A), src(B))]
    sync_packs(db, deux, fake.client())
    r = sync_packs(db, [make_pack("p1", src(A))], fake.client())
    assert (r.sources_desactivees, r.flux_desactives) == (1, 1)
    assert {f["feed_url"]: f["disabled"] for f in fake.feeds} == {A: False, B: True}
    assert sync_packs(db, [make_pack("p1", src(A))], fake.client()).flux_desactives == 0
    r = sync_packs(db, deux, fake.client())
    assert (r.flux_crees, r.erreurs) == (0, [])
    assert {f["feed_url"]: f["disabled"] for f in fake.feeds} == {A: False, B: False}


def test_flux_supprime_dans_miniflux_est_recree(db: psycopg.Connection) -> None:
    fake = FakeMiniflux()
    packs = [make_pack("p1", src(A))]
    sync_packs(db, packs, fake.client())
    fake.feeds.clear()
    r = sync_packs(db, packs, fake.client())
    assert r.flux_crees == 1
    assert lignes(db, "select miniflux_feed_id from sources") == [(fake.feeds[0]["id"],)]


def test_miniflux_injoignable_garde_la_base(db: psycopg.Connection) -> None:
    def down(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("hors ligne")

    client = MinifluxClient("http://mf", api_key="k", transport=httpx.MockTransport(down))
    r = sync_packs(db, [make_pack("p1", src(A))], client)
    assert r.sources_creees == 1
    assert len(r.erreurs) == 1
    assert "ConnectError" in r.erreurs[0]
    assert lignes(db, "select count(*) from sources") == [(1,)]


def test_langue_ecrite_et_mise_a_jour(db: psycopg.Connection) -> None:
    sync_packs(db, [make_pack("p1", src(A, langue="fr"))], None)
    assert lignes(db, "select langue from sources") == [("fr",)]
    r = sync_packs(db, [make_pack("p1", src(A, langue="en"))], None)
    assert r.sources_maj == 1
    assert lignes(db, "select langue from sources") == [("en",)]


def test_creation_lente_rattachee_apres_delai(db: psycopg.Connection) -> None:
    fake = FakeMiniflux(slow=(A,))
    r = sync_packs(db, [make_pack("p1", src(A))], fake.client())
    assert (r.flux_crees, r.flux_rattaches, r.erreurs) == (0, 1, [])
    assert lignes(db, "select miniflux_feed_id from sources") == [(fake.feeds[0]["id"],)]
    assert len(fake.feeds) == 1


def test_flux_orphelin_rattache_par_categorie_et_titre(db: psycopg.Connection) -> None:
    fake = FakeMiniflux(duplicated=(A,))
    fake.categories.append({"id": 1, "title": "P1"})
    reel = fake.add_feed("https://a.example/atom", 1, title="Un flux")
    fake.add_feed("https://x.example/atom", 1, title="Autre")
    packs = [make_pack("p1", src(A, "Un flux"))]
    r = sync_packs(db, packs, fake.client())
    assert (r.flux_crees, r.flux_rattaches, r.erreurs) == (0, 1, [])
    assert lignes(db, "select miniflux_feed_id from sources") == [(reel["id"],)]
    avant = len(fake.calls)
    r = sync_packs(db, packs, fake.client())  # idempotent : plus de création
    assert (r.flux_rattaches, r.erreurs) == (0, [])
    assert ("POST", "/v1/feeds") not in fake.calls[avant:]


def test_flux_orphelin_rattache_par_site_url(db: psycopg.Connection) -> None:
    fake = FakeMiniflux(duplicated=(A,))
    fake.categories.append({"id": 1, "title": "P1"})
    reel = fake.add_feed(
        "https://a.example/rss", 1, title="Titre du site", site_url="https://www.a.example/"
    )
    fake.add_feed("https://x.example/rss", 1, title="Autre", site_url="https://x.example/")
    r = sync_packs(db, [make_pack("p1", src(A, "Nom du pack"))], fake.client())
    assert (r.flux_rattaches, r.erreurs) == (1, [])
    assert lignes(db, "select miniflux_feed_id from sources") == [(reel["id"],)]


def test_flux_orphelin_ambigu_donne_les_deux_urls(db: psycopg.Connection) -> None:
    fake = FakeMiniflux(duplicated=(A,))
    fake.categories.append({"id": 1, "title": "P1"})
    fake.add_feed("https://a.example/rss", 1, title="Un", site_url="https://a.example/")
    fake.add_feed("https://a.example/atom", 1, title="Deux", site_url="https://a.example/")
    r = sync_packs(db, [make_pack("p1", src(A, "Nom"))], fake.client())
    assert len(r.erreurs) == 1
    for url in (A, "https://a.example/rss", "https://a.example/atom"):
        assert url in r.erreurs[0]
    assert lignes(db, "select miniflux_feed_id from sources") == [(None,)]


def test_flux_orphelin_introuvable(db: psycopg.Connection) -> None:
    fake = FakeMiniflux(duplicated=(A,))
    r = sync_packs(db, [make_pack("p1", src(A))], fake.client())
    assert len(r.erreurs) == 1
    assert A in r.erreurs[0]


def test_recherche_par_url_avant_l_id(db: psycopg.Connection) -> None:
    """Base Miniflux réinitialisée : les ids sont permutés, chaque source garde son flux."""
    fake = FakeMiniflux()
    packs = [make_pack("p1", src(A), src(B))]
    sync_packs(db, packs, fake.client())
    fa, fb = fake.feeds
    fa["id"], fb["id"] = fb["id"], fa["id"]
    r = sync_packs(db, packs, fake.client())
    assert (r.flux_crees, r.erreurs) == (0, [])
    assert dict(lignes(db, "select url, miniflux_feed_id from sources")) == {
        A: fa["id"],
        B: fb["id"],
    }


def test_id_ignore_si_le_flux_est_celui_d_une_autre_source(db: psycopg.Connection) -> None:
    fake = FakeMiniflux()
    packs = [make_pack("p1", src(A), src(B))]
    sync_packs(db, packs, fake.client())
    fake.feeds.pop(0)  # A disparaît de Miniflux ; B a gardé son id
    fake.feeds[0]["id"] = 100  # l'ancien id de A est maintenant celui du flux de B
    r = sync_packs(db, packs, fake.client())
    assert (r.flux_crees, r.erreurs) == (1, [])
    ids = dict(lignes(db, "select url, miniflux_feed_id from sources"))
    assert ids[B] == 100
    assert ids[A] not in (None, 100)


def test_groupe_renseigne_puis_mis_a_jour(db: psycopg.Connection) -> None:
    def groupe() -> str | None:
        return db.execute("select groupe from sources where url = %s", (A,)).fetchone()[0]

    sync_packs(db, [make_pack("p", src(A, groupe="France Médias Monde"))], None)
    assert groupe() == "France Médias Monde"
    rapport = sync_packs(db, [make_pack("p", src(A, groupe="Autre"))], None)
    assert groupe() == "Autre" and rapport.sources_maj == 1
    rapport = sync_packs(db, [make_pack("p", src(A))], None)
    assert groupe() is None and rapport.sources_maj == 1
    assert sync_packs(db, [make_pack("p", src(A))], None).sources_maj == 0
