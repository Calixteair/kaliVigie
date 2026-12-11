from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest

from kalivigie_worker import migrations
from kalivigie_worker.articles import ArticleIn
from kalivigie_worker.connectors import CONNECTEURS, runner
from kalivigie_worker.connectors.base import Echeance, Etat, InfoKev, Resultat
from kalivigie_worker.packs import Pack, SourceDef

REAL_MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"
URL_A = "https://a.example/kev"
URL_B = "https://b.example/eurlex"


def definition(url: str, connecteur: str) -> SourceDef:
    return SourceDef(
        nom=connecteur, url=url, niveau="officiel", connecteur=connecteur, parametres={"k": 1}
    )


def pack(*sources: SourceDef) -> Pack:
    return Pack("p", "P", 1, "", 14, False, tuple(sources), {}, (), None, {})


@pytest.fixture
def db(conn: psycopg.Connection) -> Iterator[psycopg.Connection]:
    schema = conn.execute("select current_schema()").fetchone()[0]  # type: ignore[index]
    conn.execute("create extension if not exists vector schema public")
    conn.execute(f"set search_path = {schema}, public")
    migrations.migrate(conn, REAL_MIGRATIONS)
    for url, nom in ((URL_A, "cisa_kev"), (URL_B, "eurlex")):
        conn.execute(
            "insert into sources (url, nom, niveau, type, connecteur) "
            "values (%s, %s, 'officiel', 'connecteur', %s)",
            (url, nom, nom),
        )
    conn.execute(
        "insert into sources (url, nom, niveau) values ('https://r.example/f', 'rss', 'blog')"
    )
    yield conn


@pytest.fixture(autouse=True)
def sans_delai(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "DELAI_ENTRE_SOURCES", 0)


def faux(appels: list[Any], articles: list[ArticleIn], **kw: Any) -> Any:
    def fetch(source: SourceDef, etat: Etat, client: httpx.Client, echeance: Echeance) -> Resultat:
        appels.append((source, etat))
        return Resultat(articles, **kw)

    return fetch


def art(n: int) -> ArticleIn:
    return ArticleIn(0, f"https://x.example/{n}", f"T{n}", f"texte {n}", None, html=False)


PACKS = [pack(definition(URL_A, "cisa_kev"), definition(URL_B, "eurlex"))]


def test_insere_et_met_a_jour_l_etat(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    appels: list[Any] = []
    monkeypatch.setitem(CONNECTEURS, "cisa_kev", faux(appels, [art(1), art(2)]))
    monkeypatch.setitem(CONNECTEURS, "eurlex", faux(appels, []))
    rapport = runner.run_connectors(db, PACKS, httpx.Client())
    assert (rapport.sources, rapport.inserees, rapport.erreurs) == (2, 2, [])
    assert appels[0][0].parametres == {"k": 1} and appels[0][1] == Etat()
    assert db.execute("select count(*) from articles where source_id is not null").fetchone() == (
        2,
    )
    assert db.execute("select count(*) from worker_state").fetchone() == (2,)
    rapport = runner.run_connectors(db, PACKS, httpx.Client())
    assert rapport.doublons_url == 2 and rapport.inserees == 0
    assert isinstance(appels[2][1].depuis, datetime)  # 2e passage : curseur lu


def test_erreur_isolee_et_etat_inchange(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def casse(*_: Any) -> list[ArticleIn]:
        raise httpx.ConnectError("réseau")

    monkeypatch.setitem(CONNECTEURS, "cisa_kev", casse)
    monkeypatch.setitem(CONNECTEURS, "eurlex", faux([], [art(3)]))
    rapport = runner.run_connectors(db, PACKS, httpx.Client())
    assert rapport.sources == 1 and rapport.inserees == 1
    assert len(rapport.erreurs) == 1 and "ConnectError" in rapport.erreurs[0]
    cles = [r[0] for r in db.execute("select cle from worker_state").fetchall()]
    assert len(cles) == 1


def test_echec_en_cours_d_insertion_annule_tout(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    mauvais = ArticleIn(0, "", "", "", None, html=False)  # URL vide : insertion refusée
    monkeypatch.setitem(CONNECTEURS, "cisa_kev", faux([], [art(4), mauvais]))
    monkeypatch.setitem(CONNECTEURS, "eurlex", faux([], []))
    rapport = runner.run_connectors(db, PACKS, httpx.Client())
    assert len(rapport.erreurs) == 1
    assert db.execute("select count(*) from articles").fetchone() == (0,)


def test_source_sans_definition_ou_inactive(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(CONNECTEURS, "cisa_kev", faux([], [art(5)]))
    db.execute("update sources set actif = false where url = %s", (URL_B,))
    rapport = runner.run_connectors(db, [pack(definition(URL_A, "cisa_kev"))], httpx.Client())
    assert rapport.sources == 1 and rapport.erreurs == []
    rapport = runner.run_connectors(db, [], httpx.Client())
    assert len(rapport.erreurs) == 1


def test_etat_illisible_repart_du_debut(db: psycopg.Connection) -> None:
    sid = db.execute("select id from sources where url = %s", (URL_A,)).fetchone()[0]  # type: ignore[index]
    db.execute(
        "insert into worker_state (cle, valeur) values (%s, '{\"x\": 1}')", (f"connecteur:{sid}",)
    )
    assert runner._lire_etat(db, sid) == Etat()
    db.execute(
        "update worker_state set valeur = %s::jsonb where cle = %s",
        ('{"depuis": "2026-12-01T00:00:00+00:00", "memoire": [1]}', f"connecteur:{sid}"),
    )
    assert runner._lire_etat(db, sid) == Etat()


def test_etat_du_connecteur_persiste_et_est_relu(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    curseur = datetime(2026, 12, 5, 21, 30, tzinfo=UTC)
    appels: list[Any] = []
    monkeypatch.setitem(
        CONNECTEURS,
        "cisa_kev",
        faux(appels, [], depuis=curseur, memoire={"archives": ["a"]}, ignores=2),
    )
    monkeypatch.setitem(CONNECTEURS, "eurlex", faux([], []))
    rapport = runner.run_connectors(db, PACKS, httpx.Client())
    assert rapport.ignores == 2 and rapport.erreurs == []
    runner.run_connectors(db, PACKS, httpx.Client())
    assert appels[1][1] == Etat(curseur, {"archives": ["a"]})


def test_echeance_invalide_fait_echouer_la_source(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(CONNECTEURS, "cisa_kev", faux([], []))
    monkeypatch.setitem(CONNECTEURS, "eurlex", faux([], []))
    mauvaise = SourceDef(
        nom="kev", url=URL_A, niveau="officiel", connecteur="cisa_kev",
        parametres={"echeance_secondes": 0},
    )  # fmt: skip
    rapport = runner.run_connectors(
        db, [pack(mauvaise, definition(URL_B, "eurlex"))], httpx.Client()
    )
    assert rapport.sources == 1 and "echeance_secondes" in rapport.erreurs[0]


def test_kev_ecrit_cve_infos_et_met_a_jour(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def kev(infos: list[InfoKev]) -> Any:
        return lambda *_: Resultat([art(1)], kev=infos)

    monkeypatch.setitem(CONNECTEURS, "cisa_kev", kev([InfoKev("CVE-2026-1", False)]))
    monkeypatch.setitem(CONNECTEURS, "eurlex", faux([], []))
    runner.run_connectors(db, PACKS, httpx.Client())
    ligne = "select kev, rancongiciel, cvss, nvd_le from cve_infos where cve = 'CVE-2026-1'"
    assert db.execute(ligne).fetchone() == (True, False, None, None)
    monkeypatch.setitem(CONNECTEURS, "cisa_kev", kev([InfoKev("CVE-2026-1", True)]))
    runner.run_connectors(db, PACKS, httpx.Client())
    assert db.execute(ligne).fetchone() == (True, True, None, None)


def test_kev_inchange_ne_fait_pas_avancer_maj_le(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    infos = [InfoKev("CVE-2026-1", False), InfoKev("CVE-2026-2", True)]
    monkeypatch.setitem(CONNECTEURS, "cisa_kev", lambda *_: Resultat([art(1)], kev=infos))
    monkeypatch.setitem(CONNECTEURS, "eurlex", faux([], []))
    runner.run_connectors(db, PACKS, httpx.Client())
    db.execute("update cve_infos set maj_le = '2020-01-01'")
    runner.run_connectors(db, PACKS, httpx.Client())
    assert db.execute("select count(*) from cve_infos where maj_le = '2020-01-01'").fetchone() == (
        2,
    )
    infos[0] = InfoKev("CVE-2026-1", True)  # un changement : seule cette CVE avance
    runner.run_connectors(db, PACKS, httpx.Client())
    assert db.execute("select cve from cve_infos where maj_le > '2021-01-01'").fetchall() == [
        ("CVE-2026-1",)
    ]
