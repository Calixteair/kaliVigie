"""Ordre de démarrage et réglages ajustables des compose (lecture des fichiers, sans Docker)."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

RACINE = Path(__file__).resolve().parents[2]
COMPOSES = {"dev": RACINE / "compose.yaml", "prod": RACINE / "deploy" / "prod" / "compose.yaml"}
REGLAGES = (
    "LLM_BUDGET_MENSUEL_USD",
    "SEUIL_IMPORTANT",
    "SEUIL_MAJEUR",
    "NIVEAU_PAR_DEFAUT",
    "DIGEST_HEURE",
    "LLM_MODELE_JUGE",
    "LLM_MODELE_RESUME",
    "LLM_MODELE_FIDELITE",
    "LLM_MODELE_TRI",
    "LLM_MODELE_RELECTURE",
    "RESUME_MIN_ARTICLES",
)


def services(nom: str) -> dict[str, Any]:
    return yaml.safe_load(COMPOSES[nom].read_text())["services"]


@pytest.mark.parametrize("nom", COMPOSES)
def test_ordre_db_puis_worker_puis_miniflux_et_app(nom: str) -> None:
    s = services(nom)
    assert s["worker"]["depends_on"]["db"]["condition"] == "service_healthy"
    assert set(s["worker"]["depends_on"]) == {"db"}  # pas de cycle : le worker n'attend pas l'app
    for dependant in ("miniflux", "app"):
        assert s[dependant]["depends_on"]["db"]["condition"] == "service_healthy"
        assert s[dependant]["depends_on"]["worker"]["condition"] == "service_healthy"


@pytest.mark.parametrize("nom", COMPOSES)
def test_le_worker_recoit_les_mots_de_passe_des_roles(nom: str) -> None:
    env = services(nom)["worker"]["environment"]
    assert "APP_DB_PASSWORD" in env
    assert "MINIFLUX_DB_PASSWORD" in env


@pytest.mark.parametrize("nom", COMPOSES)
def test_le_worker_est_demarre_sans_profil(nom: str) -> None:
    """Miniflux en dépend : un worker sous profil bloquerait « up db miniflux »."""
    assert "profiles" not in services(nom)["worker"]


def test_le_healthcheck_du_worker_est_le_check() -> None:
    for nom in COMPOSES:
        test = services(nom)["worker"]["healthcheck"]["test"]
        assert test[-1] == "check"


def test_reglages_ajustables_sans_release() -> None:
    """Chaque réglage est rendu par agent.hcl, accepté par setup-bao.sh et passé au worker."""
    agent = (RACINE / "deploy" / "prod" / "agent.hcl").read_text()
    setup = (RACINE / "deploy" / "prod" / "setup-bao.sh").read_text()
    optionnelles = re.search(r'^OPTIONNELLES="([^"]*)"', setup, re.MULTILINE).group(1).split()
    env = services("prod")["worker"]["environment"]
    for cle in REGLAGES:
        assert re.search(rf'^{cle}=\{{\{{ or \.Data\.data\.{cle} "" \}}\}}$', agent, re.MULTILINE)
        assert cle in optionnelles
        # Valeur par défaut sûre dans le compose : variable absente ou vide = défaut
        assert re.fullmatch(r"\$\{" + cle + r":-[^}]+\}", env[cle])
