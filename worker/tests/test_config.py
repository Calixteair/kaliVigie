from pathlib import Path

import pytest

from kalivigie_worker.config import ConfigError, load_config, mask_url


def test_database_url_obligatoire() -> None:
    with pytest.raises(ConfigError):
        load_config({})


def test_config_valide_avec_defauts() -> None:
    cfg = load_config({"DATABASE_URL": "postgresql://u:p@h/db"})
    assert cfg.log_level == "INFO"
    assert cfg.miniflux_url is None
    assert cfg.migrations_dir.name == "migrations"


def test_variables_optionnelles() -> None:
    cfg = load_config(
        {"DATABASE_URL": "x", "SMTP_PORT": "587", "LOG_LEVEL": "debug", "MIGRATIONS_DIR": "/m"}
    )
    assert cfg.smtp_port == 587
    assert cfg.log_level == "DEBUG"
    assert cfg.migrations_dir == Path("/m")


@pytest.mark.parametrize("env", [{"SMTP_PORT": "abc"}, {"LOG_LEVEL": "bavard"}])
def test_valeurs_invalides(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        load_config({"DATABASE_URL": "x", **env})


def test_mot_de_passe_masque() -> None:
    url = "postgresql://user:secret@host:5432/db"
    assert "secret" not in mask_url(url)
    assert "secret" not in repr(load_config({"DATABASE_URL": url}))


@pytest.mark.parametrize(
    ("url", "attendu"),
    [
        ("postgresql://u:p@h:5432/db", "postgresql://h:5432/db"),
        ("postgres://u@h/db?sslmode=require", "postgres://h/db"),
        ("postgresql://u:p@[::1]:5432/db", "postgresql://[::1]:5432/db"),
        ("postgresql://user:pa/ss@host/db", "***"),
        ("postgresql://user:12/ss@host/db", "***"),
        ("postgresql://host/db?user=u&password=secret", "***"),
        ("host=h user=u password=secret", "***"),
        ("postgresql://h:abc/db", "***"),
        ("postgresql://h:99999/db", "***"),
        ("", "***"),
        ("n'importe quoi", "***"),
    ],
)
def test_mask_url(url: str, attendu: str) -> None:
    result = mask_url(url)
    assert result == attendu
    assert "secret" not in result


def test_miniflux_et_packs() -> None:
    cfg = load_config(
        {
            "DATABASE_URL": "x",
            "MINIFLUX_USERNAME": "admin",
            "MINIFLUX_PASSWORD": "mdp-secret",
            "PACKS_DIR": "/p",
        }
    )
    assert cfg.miniflux_username == "admin"
    assert cfg.packs_dir == Path("/p")
    assert "mdp-secret" not in repr(cfg)
    assert load_config({"DATABASE_URL": "x"}).packs_dir.name == "packs"
