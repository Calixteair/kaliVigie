import os
import signal
from collections.abc import Iterator
from contextlib import contextmanager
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
    assert taches["analyse"] == 300.0
    assert taches["intelligence"] == 600.0
    ordre = list(taches)
    assert ordre.index("intelligence") == ordre.index("analyse") + 1
    assert taches["sommeil"] == 3600.0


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


def test_embedder_cree_une_seule_fois(monkeypatch: pytest.MonkeyPatch) -> None:
    crees: list[tuple[str, Path]] = []

    class FauxEmbedder:
        def __init__(self, modele: str, cache_dir: Path) -> None:
            crees.append((modele, cache_dir))

    monkeypatch.setattr(cli, "Embedder", FauxEmbedder)
    monkeypatch.setattr(cli, "_embedders", {})
    cfg = config()
    assert cli.get_embedder(cfg) is cli.get_embedder(cfg)
    assert len(crees) == 1


def _faux_regrouper(monkeypatch: pytest.MonkeyPatch, analyses: list[int]) -> list[int]:
    """`regrouper` renvoyant successivement ces nombres d'analyses ; trace les limites."""
    limites: list[int] = []

    def faux(
        _c: object,
        _e: object,
        _x: object,
        _p: object,
        _s: float,
        limite: int,
        centrer: bool,
        arbitrage: object,
        modele: str,
        arret: object,
    ) -> object:
        assert centrer
        limites.append(limite)
        return cli.RegroupementReport(analyses=analyses[len(limites) - 1])

    @contextmanager
    def verrou_libre(_conn: object) -> Iterator[bool]:
        yield True

    monkeypatch.setattr(cli, "verrou_analyse", verrou_libre)
    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    monkeypatch.setattr(cli, "get_embedder", lambda _c: object())
    monkeypatch.setattr(cli, "Extracteur", lambda _p: object())
    monkeypatch.setattr(cli, "regrouper", faux)
    return limites


def test_analyse_boucle_jusqu_a_epuisement(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    limites = _faux_regrouper(monkeypatch, [200, 200, 15, 0])
    rapport = cli.analyser(config(packs_dir=tmp_path), 2000)
    assert limites == [200] * 4
    assert rapport.analyses == 415


def test_analyse_respecte_la_limite(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    limites = _faux_regrouper(monkeypatch, [200, 50, 0])
    rapport = cli.analyser(config(packs_dir=tmp_path), 250)
    assert limites == [200, 50]
    assert rapport.analyses == 250


def test_analyse_s_arrete_si_rien_n_avance(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    limites = _faux_regrouper(monkeypatch, [0])
    cli.analyser(config(packs_dir=tmp_path), 2000)
    assert limites == [200]


def test_analyse_s_arrete_quand_l_arret_est_demande(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    limites = _faux_regrouper(monkeypatch, [200, 200, 200])
    arret_demande: list[bool] = []
    original = cli.regrouper

    def regrouper_puis_arret(*a: Any, **kw: Any) -> object:
        arret_demande.append(True)  # demandé pendant le premier lot
        return original(*a, **kw)

    monkeypatch.setattr(cli, "regrouper", regrouper_puis_arret)
    rapport = cli.analyser(config(packs_dir=tmp_path), 2000, lambda: bool(arret_demande))
    assert limites == [200]
    assert rapport.analyses == 200


def test_analyse_budget_de_temps_epuise(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    limites = _faux_regrouper(monkeypatch, [200])
    rapport = cli.analyser(config(packs_dir=tmp_path, analyse_budget_s=-1.0), 2000)
    assert (limites, rapport.analyses) == ([], 0)


def test_analyse_des_echecs_en_tete_ne_stoppent_pas_la_boucle(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    limites = _faux_regrouper(monkeypatch, [0, 0, 150, 0])
    erreurs = iter([5, 5, 0, 0])
    original = cli.regrouper

    def avec_erreurs(*a: Any, **kw: Any) -> object:
        rapport = original(*a, **kw)
        rapport.erreurs = next(erreurs)  # type: ignore[attr-defined]
        return rapport

    monkeypatch.setattr(cli, "regrouper", avec_erreurs)
    rapport = cli.analyser(config(packs_dir=tmp_path), 2000)
    assert len(limites) == 4
    assert (rapport.analyses, rapport.erreurs) == (150, 10)


def test_analyse_ignoree_si_une_autre_tourne(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    limites = _faux_regrouper(monkeypatch, [200])

    @contextmanager
    def occupe(_conn: object) -> Iterator[bool]:
        yield False

    monkeypatch.setattr(cli, "verrou_analyse", occupe)
    rapport = cli.analyser(config(packs_dir=tmp_path), 2000)
    assert (limites, rapport.analyses) == ([], 0)


def test_commande_analyse_limite(monkeypatch: pytest.MonkeyPatch) -> None:
    vus: list[int | None] = []
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    monkeypatch.setattr(cli, "cmd_analyse", lambda _c, limite=None: vus.append(limite) or 0)
    assert cli.main(["analyse", "--limite", "5"]) == 0
    assert vus == [5]
    with pytest.raises(SystemExit):
        cli.main(["sync", "--limite", "5"])


def test_reinitialiser_exige_oui_et_analyse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    appels: list[str] = []
    monkeypatch.setattr(cli, "cmd_reinitialiser", lambda _c: appels.append("reinit") or 0)
    for argv in (["analyse", "--reinitialiser"], ["analyse", "--oui"], ["sync", "--oui"]):
        with pytest.raises(SystemExit):
            cli.main(argv)
    assert appels == []
    assert cli.main(["analyse", "--reinitialiser", "--oui"]) == 0
    assert appels == ["reinit"]


def test_arbitrage_sans_cle_pas_de_juge() -> None:
    with cli.creer_arbitrage(config(), FausseConn()) as arb:  # type: ignore[arg-type]
        assert arb.juge is None


def test_arbitrage_avec_cle_et_seuils_de_la_config() -> None:
    cfg = config(openrouter_api_key="k", seuil_candidat=0.4, seuil_auto=0.9)  # noqa: S106
    with cli.creer_arbitrage(cfg, FausseConn()) as arb:  # type: ignore[arg-type]
        assert arb.juge is not None
        assert (arb.seuil_candidat, arb.seuil_auto) == (0.4, 0.9)
        assert arb.ferme() is False


def test_reinitialiser_exige_kalivigie_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    def pas_de_connexion(_url: str) -> None:
        raise AssertionError("aucune connexion sans KALIVIGIE_DEV")

    monkeypatch.setattr(cli, "connect", pas_de_connexion)
    assert cli.cmd_reinitialiser(config()) == 1
    assert cli.cmd_reinitialiser(config(dev=False)) == 1


def test_reinitialiser_refus_de_la_base_donne_un_code_d_erreur(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_conn: object) -> int:
        raise cli.ReinitialisationRefusee("votes n'est pas vide")

    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    monkeypatch.setattr(cli, "reinitialiser", refuse)
    assert cli.cmd_reinitialiser(config(dev=True)) == 1


def test_reinitialiser_en_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    monkeypatch.setattr(cli, "reinitialiser", lambda _c: 3)
    assert cli.cmd_reinitialiser(config(dev=True)) == 0


def test_prod_sans_kalivigie_dev() -> None:
    compose = Path(__file__).resolve().parents[2] / "deploy" / "prod" / "compose.yaml"
    assert "KALIVIGIE_DEV" not in compose.read_text()


def test_commande_intelligence_limite(monkeypatch: pytest.MonkeyPatch) -> None:
    vus: list[int | None] = []
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    monkeypatch.setattr(cli, "cmd_intelligence", lambda _c, limite=None: vus.append(limite) or 0)
    assert cli.main(["intelligence", "--limite", "5"]) == 0
    assert cli.main(["intelligence"]) == 0
    assert vus == [5, None]


def test_limite_refusee_hors_analyse_et_intelligence() -> None:
    with pytest.raises(SystemExit):
        cli.main(["sync", "--limite", "5"])
    with pytest.raises(SystemExit):
        cli.main(["intelligence", "--limite", "0"])


def test_cmd_intelligence_code_retour(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    rapports = iter([cli.RapportIntelligence(), cli.RapportIntelligence(erreurs=1)])
    vus: list[int] = []

    def faux(_c: object, _p: object, _a: object, _arret: object, limite: int) -> object:
        vus.append(limite)
        return next(rapports)

    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    monkeypatch.setattr(cli, "passer", faux)
    cfg = config(packs_dir=tmp_path)
    assert cli.cmd_intelligence(cfg, 7) == 0
    assert cli.cmd_intelligence(cfg) == 1
    assert vus[0] == 7 and vus[1] > 10**6


def test_tache_intelligence_transmet_l_arret(monkeypatch: pytest.MonkeyPatch) -> None:
    vus: list[object] = []
    monkeypatch.setattr(cli, "intelligence", lambda _c, arret, **_k: vus.append(arret()) or None)
    cli._intelligence_task(config(), lambda: True)
    assert vus == [True]


@pytest.mark.usefixtures("restore_signals")
def test_run_initialise_la_base_avant_les_migrations(monkeypatch: pytest.MonkeyPatch) -> None:
    appels: list[str] = []

    class FauxScheduler(cli.Scheduler):
        def run(self) -> None:
            appels.append("planificateur")

    monkeypatch.setattr(cli, "Scheduler", FauxScheduler)
    monkeypatch.setattr(cli, "cmd_init_base", lambda _c: appels.append("init-base") or 0)
    monkeypatch.setattr(cli, "cmd_migrate", lambda _c: appels.append("migrate") or 0)
    cli.cmd_run(config(app_db_password="a", miniflux_db_password="m"))  # noqa: S106
    assert appels == ["init-base", "migrate", "planificateur"]


@pytest.mark.usefixtures("restore_signals")
def test_run_sans_mots_de_passe_saute_l_initialisation(monkeypatch: pytest.MonkeyPatch) -> None:
    appels: list[str] = []

    class FauxScheduler(cli.Scheduler):
        def run(self) -> None:
            return None

    monkeypatch.setattr(cli, "Scheduler", FauxScheduler)
    monkeypatch.setattr(cli, "cmd_init_base", lambda _c: appels.append("init-base") or 0)
    monkeypatch.setattr(cli, "cmd_migrate", lambda _c: appels.append("migrate") or 0)
    cli.cmd_run(config(app_db_password="a"))  # noqa: S106
    assert appels == ["migrate"]


def test_init_base_exige_les_deux_mots_de_passe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "connect", lambda _url: pytest.fail("aucune connexion attendue"))
    assert cli.cmd_init_base(config()) == 1
    assert cli.cmd_init_base(config(app_db_password="a")) == 1  # noqa: S106


def test_init_base_passe_les_mots_de_passe(monkeypatch: pytest.MonkeyPatch) -> None:
    recu: list[tuple[str, str]] = []
    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    monkeypatch.setattr(cli.initbase, "initialiser", lambda _c, a, m: recu.append((a, m)))
    assert cli.cmd_init_base(config(app_db_password="a", miniflux_db_password="m")) == 0  # noqa: S106
    assert recu == [("a", "m")]


def test_check_echoue_si_l_initialisation_manque(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    monkeypatch.setattr(cli.initbase, "manquants", lambda _c: ["rôle miniflux"])
    monkeypatch.setattr(cli.migrations, "pending", lambda _c, _d: [])
    assert cli.cmd_check(config(app_db_password="a", miniflux_db_password="m")) == 1  # noqa: S106
    # Sans mots de passe configurés, l'initialisation n'est pas exigée
    assert cli.cmd_check(config()) == 0
