from pathlib import Path

import pytest

from kalivigie_worker.config import (
    DEFAULT_MODELE_FIDELITE,
    DEFAULT_MODELE_RESUME,
    DEFAULT_MODELE_TRI,
    ConfigError,
    load_config,
    mask_url,
)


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


def test_embeddings_defauts() -> None:
    cfg = load_config({"DATABASE_URL": "x"})
    assert cfg.embedding_model == "intfloat/multilingual-e5-small"
    assert cfg.embedding_cache is None  # cache par défaut de Hugging Face
    assert cfg.seuil_similarite == 0.72


def test_embeddings_surcharge() -> None:
    cfg = load_config(
        {
            "DATABASE_URL": "x",
            "EMBEDDING_MODEL": "autre/modele",
            "EMBEDDING_CACHE": "/c",
            "SEUIL_SIMILARITE": "0.9",
        }
    )
    assert (cfg.embedding_model, cfg.embedding_cache, cfg.seuil_similarite) == (
        "autre/modele",
        Path("/c"),
        0.9,
    )
    zero = {"DATABASE_URL": "x", "SEUIL_SIMILARITE": "0", "SEUIL_CANDIDAT": "0"}
    assert load_config(zero).seuil_similarite == 0.0


@pytest.mark.parametrize("seuil", ["abc", "-0.1", "1.5", "nan", "inf"])
def test_seuil_invalide(seuil: str) -> None:
    with pytest.raises(ConfigError):
        load_config({"DATABASE_URL": "x", "SEUIL_SIMILARITE": seuil})


def test_centrer_corpus() -> None:
    assert load_config({"DATABASE_URL": "x"}).centrer_corpus is True
    brut = {"DATABASE_URL": "x", "CENTRER_CORPUS": "0", "SEUIL_CANDIDAT": "0.7"}
    assert load_config(brut).centrer_corpus is False
    with pytest.raises(ConfigError):
        load_config({"DATABASE_URL": "x", "CENTRER_CORPUS": "peut-être"})


def test_llm_defauts_et_surcharge() -> None:
    cfg = load_config({"DATABASE_URL": "x"})
    assert (cfg.seuil_candidat, cfg.seuil_auto, cfg.llm_budget_mensuel_usd) == (0.5, 1.0, 10.0)
    assert cfg.llm_modele_juge
    cfg = load_config(
        {
            "DATABASE_URL": "x",
            "SEUIL_CANDIDAT": "0.4",
            "SEUIL_AUTO": "0.9",
            "LLM_MODELE_JUGE": "a/b",
            "LLM_BUDGET_MENSUEL_USD": "0.5",
        }
    )
    assert (cfg.seuil_candidat, cfg.seuil_auto) == (0.4, 0.9)
    assert (cfg.llm_modele_juge, cfg.llm_budget_mensuel_usd) == ("a/b", 0.5)


def test_modeles_resume_et_tri() -> None:
    cfg = load_config({"DATABASE_URL": "x"})
    assert cfg.llm_modele_resume == DEFAULT_MODELE_RESUME
    assert cfg.llm_modele_tri == DEFAULT_MODELE_TRI
    cfg = load_config({"DATABASE_URL": "x", "LLM_MODELE_RESUME": "a/r", "LLM_MODELE_TRI": " b/t "})
    assert (cfg.llm_modele_resume, cfg.llm_modele_tri) == ("a/r", "b/t")
    vide = load_config({"DATABASE_URL": "x", "LLM_MODELE_RESUME": "  "})
    assert vide.llm_modele_resume == DEFAULT_MODELE_RESUME


def test_modele_fidelite() -> None:
    cfg = load_config({"DATABASE_URL": "x"})
    assert cfg.llm_modele_fidelite == DEFAULT_MODELE_FIDELITE == "google/gemini-3.1-flash-lite"
    cfg = load_config({"DATABASE_URL": "x", "LLM_MODELE_FIDELITE": " a/f "})
    assert cfg.llm_modele_fidelite == "a/f"
    assert load_config({"DATABASE_URL": "x", "LLM_MODELE_FIDELITE": " "}).llm_modele_fidelite == (
        DEFAULT_MODELE_FIDELITE
    )


def test_raisonnement_par_tache() -> None:
    cfg = load_config({"DATABASE_URL": "x"})
    assert (cfg.llm_raisonnement_resume, cfg.llm_raisonnement_tri) == (None, None)
    assert cfg.llm_raisonnement_juge is None
    cfg = load_config(
        {
            "DATABASE_URL": "x",
            "LLM_RAISONNEMENT_RESUME": "oui",
            "LLM_RAISONNEMENT_TRI": "NON",
            "LLM_RAISONNEMENT_JUGE": "auto",
        }
    )
    assert (cfg.llm_raisonnement_resume, cfg.llm_raisonnement_tri) == (True, False)
    assert cfg.llm_raisonnement_juge is None
    with pytest.raises(ConfigError, match="LLM_RAISONNEMENT_TRI"):
        load_config({"DATABASE_URL": "x", "LLM_RAISONNEMENT_TRI": "peut-être"})


@pytest.mark.parametrize(
    "env",
    [
        {"SEUIL_CANDIDAT": "2"},
        {"SEUIL_AUTO": "abc"},
        {"LLM_BUDGET_MENSUEL_USD": "-1"},
        {"LLM_BUDGET_MENSUEL_USD": "nan"},
        {"LLM_BUDGET_MENSUEL_USD": "inf"},
    ],
)
def test_llm_valeurs_invalides(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        load_config({"DATABASE_URL": "x", **env})


@pytest.mark.parametrize(
    "env",
    [
        {"SEUIL_CANDIDAT": "0.8"},  # candidat > similarité (0,72 par défaut)
        {"SEUIL_SIMILARITE": "0.4"},  # similarité < candidat (0,5 par défaut)
        {"SEUIL_AUTO": "0.6"},  # auto < similarité
        {"SEUIL_SIMILARITE": "0.9", "SEUIL_AUTO": "0.8"},
    ],
)
def test_seuils_incoherents(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError, match="SEUIL_CANDIDAT <= SEUIL_SIMILARITE <= SEUIL_AUTO"):
        load_config({"DATABASE_URL": "x", **env})


def test_seuils_egaux_acceptes() -> None:
    cfg = load_config(
        {
            "DATABASE_URL": "x",
            "SEUIL_CANDIDAT": "0.8",
            "SEUIL_SIMILARITE": "0.8",
            "SEUIL_AUTO": "0.8",
        }
    )
    assert cfg.seuil_candidat == cfg.seuil_similarite == cfg.seuil_auto == 0.8


def test_sans_recentrage_un_seuil_candidat_bas_est_refuse() -> None:
    with pytest.raises(ConfigError, match="CENTRER_CORPUS=0"):
        load_config({"DATABASE_URL": "x", "CENTRER_CORPUS": "0"})  # candidat 0,5 par défaut
    with pytest.raises(ConfigError, match="CENTRER_CORPUS=0"):
        load_config({"DATABASE_URL": "x", "CENTRER_CORPUS": "0", "SEUIL_CANDIDAT": "0.69"})


def test_dev_et_budget_de_l_analyse() -> None:
    cfg = load_config({"DATABASE_URL": "x"})
    assert (cfg.dev, cfg.analyse_budget_s) == (False, 600.0)
    cfg = load_config({"DATABASE_URL": "x", "KALIVIGIE_DEV": "1", "ANALYSE_BUDGET_SECONDES": "90"})
    assert (cfg.dev, cfg.analyse_budget_s) == (True, 90.0)


@pytest.mark.parametrize(
    "env",
    [
        {"ANALYSE_BUDGET_SECONDES": "0"},
        {"ANALYSE_BUDGET_SECONDES": "-5"},
        {"ANALYSE_BUDGET_SECONDES": "inf"},
        {"ANALYSE_BUDGET_SECONDES": "x"},
        {"KALIVIGIE_DEV": "oui"},
    ],
)
def test_budget_analyse_et_dev_invalides(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        load_config({"DATABASE_URL": "x", **env})


def test_resume_min_articles() -> None:
    assert load_config({"DATABASE_URL": "x"}).resume_min_articles == 2
    vide = load_config({"DATABASE_URL": "x", "RESUME_MIN_ARTICLES": " "})
    assert vide.resume_min_articles == 2
    un = load_config({"DATABASE_URL": "x", "RESUME_MIN_ARTICLES": "1"})
    assert un.resume_min_articles == 1
    trois = load_config({"DATABASE_URL": "x", "RESUME_MIN_ARTICLES": " 3 "})
    assert trois.resume_min_articles == 3


@pytest.mark.parametrize("valeur", ["0", "-1", "1.5", "abc", "²"])
def test_resume_min_articles_invalide(valeur: str) -> None:
    with pytest.raises(ConfigError, match="RESUME_MIN_ARTICLES"):
        load_config({"DATABASE_URL": "x", "RESUME_MIN_ARTICLES": valeur})


def test_defauts_de_l_intelligence() -> None:
    cfg = load_config({"DATABASE_URL": "x"})
    assert (cfg.seuil_important, cfg.seuil_majeur) == (0.4, 0.7)
    assert cfg.niveau_par_defaut == "important"
    assert cfg.llm_modele_relecture == "google/gemini-3.1-flash-lite"
    assert cfg.intelligence_budget_s == 600.0


def test_intelligence_personnalisee() -> None:
    cfg = load_config(
        {
            "DATABASE_URL": "x",
            "SEUIL_IMPORTANT": "0.2",
            "SEUIL_MAJEUR": "0.9",
            "NIVEAU_PAR_DEFAUT": "MAJEUR",
            "LLM_MODELE_RELECTURE": "mistralai/mistral-medium-3-5",
            "INTELLIGENCE_BUDGET_SECONDES": "120",
        }
    )
    assert (cfg.seuil_important, cfg.seuil_majeur) == (0.2, 0.9)
    assert cfg.niveau_par_defaut == "majeur"
    assert cfg.llm_modele_relecture == "mistralai/mistral-medium-3-5"
    assert cfg.intelligence_budget_s == 120.0


@pytest.mark.parametrize(
    "env",
    [
        {"NIVEAU_PAR_DEFAUT": "enorme"},
        {"SEUIL_IMPORTANT": "1.5"},
        {"SEUIL_MAJEUR": "nan"},
        {"SEUIL_IMPORTANT": "0.7", "SEUIL_MAJEUR": "0.6"},
        {"INTELLIGENCE_BUDGET_SECONDES": "0"},
        {"INTELLIGENCE_BUDGET_SECONDES": "abc"},
        {"LLM_MODELE_RELECTURE": "anthropic/claude-sonnet-5.5"},  # même famille que le résumeur
        {"LLM_MODELE_RESUME": "openai/gpt-5.4", "LLM_MODELE_RELECTURE": "OpenAI/gpt-5.4-mini"},
    ],
)
def test_intelligence_invalide(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        load_config({"DATABASE_URL": "x", **env})
