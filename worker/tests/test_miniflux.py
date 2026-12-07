import json
from collections.abc import Callable

import httpx
import pytest

from kalivigie_worker.miniflux import MinifluxClient, MinifluxError

Handler = Callable[[httpx.Request], httpx.Response]


def transport(fn: Handler) -> httpx.MockTransport:
    return httpx.MockTransport(fn)


JETON = "jeton-" + "test"


def client(mock: httpx.MockTransport, api_key: str | None = JETON) -> MinifluxClient:
    return MinifluxClient("http://mf:8080/", api_key=api_key, transport=mock)


def test_cle_api_en_en_tete() -> None:
    vus: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        vus.append(req)
        return httpx.Response(200, json=[{"id": 1, "title": "cyber"}])

    assert client(transport(handler)).categories() == [{"id": 1, "title": "cyber"}]
    assert vus[0].url == "http://mf:8080/v1/categories"
    assert vus[0].headers["X-Auth-Token"] == JETON
    assert "authorization" not in vus[0].headers


def test_basic_auth_sans_cle() -> None:
    vus: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        vus.append(req)
        return httpx.Response(200, json=[])

    basic = MinifluxClient(
        "http://mf:8080",
        username="admin",
        password="pw",  # noqa: S106
        transport=transport(handler),
    )
    basic.feeds()
    assert vus[0].headers["authorization"].startswith("Basic ")
    assert "x-auth-token" not in vus[0].headers


def test_sans_identifiants() -> None:
    with pytest.raises(MinifluxError):
        MinifluxClient("http://mf")


def test_creations() -> None:
    corps: list[tuple[str, str, dict]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        corps.append((req.method, req.url.path, json.loads(req.content)))
        if req.url.path == "/v1/feeds" and req.method == "POST":
            return httpx.Response(201, json={"feed_id": 42})
        return httpx.Response(201, json={"id": 3, "title": "cyber"})

    c = client(transport(handler))
    assert c.create_category("cyber")["id"] == 3
    assert c.create_feed("https://a/feed", 3) == 42
    c.update_feed(42, disabled=True)
    assert corps == [
        ("POST", "/v1/categories", {"title": "cyber"}),
        ("POST", "/v1/feeds", {"feed_url": "https://a/feed", "category_id": 3, "crawler": True}),
        ("PUT", "/v1/feeds/42", {"disabled": True}),
    ]


def test_entries_parametres() -> None:
    vus: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        vus.append(req)
        return httpx.Response(200, json={"total": 1, "entries": [{"id": 8}]})

    assert client(transport(handler)).entries(7, limit=50) == [{"id": 8}]
    assert dict(vus[0].url.params) == {
        "after_entry_id": "7",
        "order": "id",
        "direction": "asc",
        "limit": "50",
    }
    assert "status" not in vus[0].url.params


def test_erreur_http_sans_secret() -> None:
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error_message": "This feed already exists"})

    with pytest.raises(MinifluxError) as exc:
        client(transport(handler)).create_feed("https://a/feed", 1)
    assert exc.value.status == 400
    assert "already exists" in str(exc.value)
    assert JETON not in str(exc.value)


def test_erreur_reseau_et_reponse_invalide() -> None:
    def coupe(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("délai dépassé")

    with pytest.raises(MinifluxError, match="ConnectTimeout"):
        client(transport(coupe)).feeds()
    with pytest.raises(MinifluxError, match="non JSON"):
        client(transport(lambda _r: httpx.Response(200, text="<html>"))).feeds()


def test_delai_dedie_a_la_creation_de_flux() -> None:
    delais: dict[str, httpx.Timeout] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        delais[req.url.path + req.method] = httpx.Timeout(**req.extensions["timeout"])
        return httpx.Response(201, json={"feed_id": 1})

    c = client(transport(handler))
    c.create_feed("https://a/feed", 1)
    c.feeds()
    assert delais["/v1/feedsPOST"].read == 120
    assert delais["/v1/feedsGET"].read == 20


def test_delai_de_creation_configurable() -> None:
    delais: list[float | None] = []

    def handler(req: httpx.Request) -> httpx.Response:
        delais.append(req.extensions["timeout"]["read"])
        return httpx.Response(201, json={"feed_id": 1})

    c = MinifluxClient("http://mf", api_key=JETON, create_timeout=300, transport=transport(handler))
    c.create_feed("https://a/feed", 1)
    assert delais == [300]
