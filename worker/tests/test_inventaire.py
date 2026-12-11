from pathlib import Path

import psycopg
import pytest

from kalivigie_worker import __main__ as cli
from kalivigie_worker import inventaire as inv
from kalivigie_worker.config import Config


def test_ajouter_met_a_jour_et_retirer(db: psycopg.Connection) -> None:
    assert inv.ajouter(db, " Fortinet ", ["FortiOS", " fortios ", ""])
    assert not inv.ajouter(db, "FORTINET", ["FortiGate"])
    assert inv.charger(db) == [inv.Produit("Fortinet", ("FortiGate",))]
    assert inv.retirer(db, "fortinet")
    assert not inv.retirer(db, "fortinet")
    assert inv.charger(db) == []


def test_nom_invalide(db: psycopg.Connection) -> None:
    with pytest.raises(ValueError, match="nom de produit"):
        inv.ajouter(db, "  ")


def test_inventaire_global_unique_et_insensible_a_la_casse(db: psycopg.Connection) -> None:
    inv.ajouter(db, "Nginx")
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute("insert into inventaire (produit) values ('NGINX')")


def test_readd_sans_alias_garde_les_alias_et_liste_vide_les_efface(db: psycopg.Connection) -> None:
    inv.ajouter(db, "Fortinet", ["FortiOS"])
    assert not inv.ajouter(db, "Fortinet")
    assert inv.charger(db) == [inv.Produit("Fortinet", ("FortiOS",))]
    inv.ajouter(db, "Fortinet", [])
    assert inv.charger(db) == [inv.Produit("Fortinet")]


@pytest.mark.parametrize(("produit", "alias"), [("Go", []), ("Nginx", ["ng"]), ("x" * 101, [])])
def test_nom_ou_alias_trop_court_ou_trop_long(
    db: psycopg.Connection, produit: str, alias: list[str]
) -> None:
    with pytest.raises(ValueError, match="golang|100"):
        inv.ajouter(db, produit, alias)
    assert inv.charger(db) == []


@pytest.fixture
def cli_db(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> Config:
    class Conn:
        def __enter__(self) -> psycopg.Connection:
            return db

        def __exit__(self, *_a: object) -> None:
            return None

    monkeypatch.setattr(cli, "connect", lambda _url: Conn())
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    return Config(database_url="postgresql://u:p@h/db", migrations_dir=Path("."))


def test_cli_lister_ajouter_retirer(
    cli_db: Config, db: psycopg.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["inventaire", "ajouter", "Fortinet", "--alias", "FortiOS,FortiGate"]) == 0
    assert cli.main(["inventaire", "lister"]) == 0
    assert "Fortinet (alias : FortiOS, FortiGate)" in capsys.readouterr().out
    assert cli.main(["inventaire", "retirer", "fortinet"]) == 0
    assert cli.main(["inventaire", "retirer", "fortinet"]) == 1
    assert inv.charger(db) == []


@pytest.mark.parametrize(
    "argv",
    [
        ["inventaire"],
        ["inventaire", "lister", "x"],
        ["inventaire", "ajouter"],
        ["inventaire", "retirer", "x", "--alias", "a"],
        ["inventaire", "supprimer", "x"],
        ["sync", "--alias", "a"],
    ],
)
def test_cli_arguments_refuses(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(argv)


def test_cli_erreurs_propres_code_2(cli_db: Config, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["inventaire", "ajouter", "Go"]) == 2
    assert cli.main(["inventaire", "ajouter", "   "]) == 2
    assert cli.main(["inventaire", "ajouter", "x" * 101]) == 2
    assert cli.main(["inventaire", "ajouter", "Go", "--alias", "golang"]) == 2


def test_cli_alias_conserves_puis_vides(cli_db: Config, db: psycopg.Connection) -> None:
    cli.main(["inventaire", "ajouter", "Fortinet", "--alias", "FortiOS"])
    cli.main(["inventaire", "ajouter", "Fortinet"])
    assert inv.charger(db)[0].alias == ("FortiOS",)
    cli.main(["inventaire", "ajouter", "Fortinet", "--alias", ""])
    assert inv.charger(db)[0].alias == ()
