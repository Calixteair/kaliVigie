import os
import signal
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kalivigie_worker import __main__ as cli
from kalivigie_worker.config import Config


@pytest.fixture
def restore_signals() -> Iterator[None]:
    old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    yield
    for sig, handler in old.items():
        signal.signal(sig, handler)


@pytest.mark.usefixtures("restore_signals")
def test_arret_pendant_migration(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un SIGTERM reçu pendant la migration la laisse finir, puis run sort sans boucler."""
    finished: list[bool] = []

    def fake_migrate(_config: Config) -> int:
        os.kill(os.getpid(), signal.SIGTERM)
        finished.append(True)
        return 0

    monkeypatch.setattr(cli, "cmd_migrate", fake_migrate)
    assert cli.cmd_run(Config(database_url="x", migrations_dir=Path("."))) == 0
    assert finished == [True]


class FausseConn:
    def __enter__(self) -> "FausseConn":
        return self

    def __exit__(self, *_a: object) -> None:
        return None


def config(**kw: Any) -> Config:
    return Config(database_url="postgresql://u:p@h/db", migrations_dir=Path("."), **kw)


def test_client_miniflux_selon_la_config() -> None:
    with cli.miniflux_client(config()) as c:
        assert c is None
    with cli.miniflux_client(config(miniflux_url="http://mf")) as c:
        assert c is None
    with cli.miniflux_client(config(miniflux_url="http://mf", miniflux_api_key="k")) as c:
        assert c is not None
    login = config(miniflux_url="http://mf", miniflux_username="u", miniflux_password="p")  # noqa: S106
    with cli.miniflux_client(login) as c:
        assert c is not None


def test_ingest_sans_miniflux_est_une_erreur(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    assert cli.cmd_ingest(config()) == 1


@pytest.mark.usefixtures("restore_signals")
def test_run_enregistre_les_taches(monkeypatch: pytest.MonkeyPatch) -> None:
    taches: dict[str, float] = {}

    class FauxScheduler(cli.Scheduler):
        def register(self, name: str, interval: float, func: object) -> None:
            taches[name] = interval

        def run(self) -> None:
            return None

    monkeypatch.setattr(cli, "Scheduler", FauxScheduler)
    monkeypatch.setattr(cli, "cmd_migrate", lambda _c: 0)
    assert cli.cmd_run(config()) == 0
    assert taches["sync_packs"] == 3600.0
    assert taches["ingest_miniflux"] == 900.0
    assert taches["connectors"] == 3600.0


def test_tache_ingestion_sans_miniflux_ne_fait_rien(monkeypatch: pytest.MonkeyPatch) -> None:
    def interdit(*_a: object, **_k: object) -> None:
        raise AssertionError("ne doit pas être appelé")

    monkeypatch.setattr(cli, "connect", interdit)
    monkeypatch.setattr(cli, "ingest_miniflux", interdit)
    cli._ingest_task(config())


def test_tache_ingestion_appelle_ingest(monkeypatch: pytest.MonkeyPatch) -> None:
    appels: list[object] = []

    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    monkeypatch.setattr(cli, "ingest_miniflux", lambda conn, client: appels.append(client))
    cli._ingest_task(config(miniflux_url="http://mf", miniflux_api_key="k"))
    assert len(appels) == 1


def test_sync_sans_miniflux_charge_les_packs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    vus: list[tuple[int, object]] = []

    class Rapport:
        erreurs: list[str] = []

    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())

    def faux_sync(_conn: object, packs: list[object], client: object) -> Rapport:
        vus.append((len(packs), client))
        return Rapport()

    monkeypatch.setattr(cli, "sync_packs", faux_sync)
    assert cli.cmd_sync(config(packs_dir=tmp_path)) == 0
    assert vus == [(0, None)]


@pytest.mark.parametrize(("erreurs", "code"), [([], 0), (["x : échec"], 1)])
def test_connectors_code_retour(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, erreurs: list[str], code: int
) -> None:
    vus: list[int] = []

    class Rapport:
        pass

    rapport = Rapport()
    rapport.erreurs = erreurs  # type: ignore[attr-defined]

    def faux_run(_conn: object, packs: list[object]) -> Rapport:
        vus.append(len(packs))
        return rapport

    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    monkeypatch.setattr(cli, "run_connectors", faux_run)
    assert cli.cmd_connectors(config(packs_dir=tmp_path)) == code
    assert vus == [0]


def test_tache_connectors_appelle_la_commande(monkeypatch: pytest.MonkeyPatch) -> None:
    appels: list[Config] = []
    monkeypatch.setattr(cli, "cmd_connectors", lambda c: appels.append(c) or 0)
    cfg = config()
    cli._connectors_task(cfg)
    assert appels == [cfg]
