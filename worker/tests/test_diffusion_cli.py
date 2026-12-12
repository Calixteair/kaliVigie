from pathlib import Path
from typing import Any

import pytest
from diffusion_outils import config

from kalivigie_worker import __main__ as cli
from kalivigie_worker.config import ConfigError, load_config

BASE = {"DATABASE_URL": "postgresql://u:p@h/db"}


def test_config_diffusion_par_defaut_et_valeurs() -> None:
    c = load_config(BASE)
    assert (c.digest_heure, c.origine_app, c.ntfy_url, c.ntfy_token) == (7, None, None, None)
    c = load_config(
        {
            **BASE,
            "DIGEST_HEURE": "6",
            "ORIGINE_APP": "https://vigie.exemple.test/",
            "NTFY_URL": "https://ntfy.exemple.test",
            "NTFY_TOKEN": "tk",
        }
    )
    assert (c.digest_heure, c.origine_app, c.ntfy_token) == (6, "https://vigie.exemple.test", "tk")


@pytest.mark.parametrize(
    "env",
    [
        {"DIGEST_HEURE": "24"},
        {"DIGEST_HEURE": "7h"},
        {"DIGEST_HEURE": "-1"},
        {"ORIGINE_APP": "vigie.test"},
        {"ORIGINE_APP": "https://u:p@vigie.test"},
        {"ORIGINE_APP": "https://vigie.test/?x=1"},
        {"NTFY_URL": "ftp://ntfy.test"},
    ],
)
def test_config_diffusion_invalide(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        load_config({**BASE, **env})


@pytest.mark.parametrize(
    "argv",
    [
        ["digest", "--force"],
        ["digest", "--apercu"],
        ["digest", "--force", "--apercu", "--user", "1"],
        ["digest", "--sortie", "x.html"],
        ["analyse", "--user", "1"],
        ["intelligence", "--apercu"],
    ],
)
def test_cli_options_du_digest_refusees(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as sortie:
        cli.main(argv)
    assert sortie.value.code == 2


def test_cli_digest_options_valides(monkeypatch: pytest.MonkeyPatch) -> None:
    appels: list[tuple[Any, ...]] = []
    monkeypatch.setattr(cli, "load_config", lambda: config())
    monkeypatch.setattr(cli, "cmd_digest", lambda *a: appels.append(a) or 0)
    assert cli.main(["digest", "--force", "--user", "3"]) == 0
    assert cli.main(["digest", "--apercu", "--user", "3", "--sortie", "x.html"]) == 0
    assert cli.main(["digest"]) == 0
    assert [a[1:] for a in appels] == [
        (3, True, False, None),
        (3, False, True, Path("x.html")),
        (None, False, False, None),
    ]


class FausseConn:
    def __enter__(self) -> "FausseConn":
        return self

    def __exit__(self, *_a: object) -> None:
        return None


@pytest.mark.parametrize("ignore", [False, True])
def test_alertes_apres_le_passage_intelligence(
    monkeypatch: pytest.MonkeyPatch, ignore: bool
) -> None:
    class Rapport:
        pass

    rapport = Rapport()
    rapport.ignore = ignore  # type: ignore[attr-defined]
    alertes: list[object] = []
    monkeypatch.setattr(cli, "connect", lambda _url: FausseConn())
    monkeypatch.setattr(cli, "load_packs", lambda _d: [])
    monkeypatch.setattr(cli, "passer", lambda *_a, **_k: rapport)
    monkeypatch.setattr(cli.diffusion_alertes, "alerter", lambda conn, cfg: alertes.append(cfg))
    assert cli.intelligence(config()) is rapport
    assert len(alertes) == (0 if ignore else 1)
