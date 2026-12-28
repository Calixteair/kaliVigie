"""Configuration du worker, lue depuis les variables d'environnement."""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

DEFAULT_EMBEDDING_MODEL = "intfloat/multilingual-e5-small"
DEFAULT_SEUIL = 0.72  # cosinus recentré sur le corpus, voir docs/p2-reglage.md
DEFAULT_SEUIL_CANDIDAT = 0.5  # sous ce cosinus, un sujet n'est pas soumis au juge LLM
DEFAULT_SEUIL_AUTO = 1.0  # au-dessus, rattachement sans juge ; 1.0 = raccourci désactivé
DEFAULT_MODELE_JUGE = "mistralai/mistral-small-2603"
# Juge de fidélité des résumés. Sonnet 5.5 (banc des juges, docs/p3-banc.md) coûtait 0,9 $ en 18 h
# de production : Gemini 3.1 flash-lite, d'une autre famille que le résumeur, l'a remplacé
# (docs/p3-banc.md, « Rodage en production »).
DEFAULT_MODELE_FIDELITE = "google/gemini-3.1-flash-lite"
# Figés par le banc d'essai de P3 (docs/p3-banc.md).
DEFAULT_MODELE_RESUME = "anthropic/claude-haiku-5.5"
DEFAULT_MODELE_TRI = "anthropic/claude-haiku-5.5"
# Relecture anti-biais : une autre famille que le résumeur (Anthropic), pas un modèle chinois.
# Gemini 3.1 flash-lite : 0,25 / 1,50 USD le million de jetons (OpenRouter), 3 fois moins cher
# que GPT-5.4 mini.
DEFAULT_MODELE_RELECTURE = "google/gemini-3.1-flash-lite"
DEFAULT_RESUME_MIN_ARTICLES = 2  # articles minimum pour résumer un sujet, sauf s'il est urgent
DEFAULT_BUDGET_MENSUEL_USD = 10.0
DEFAULT_SEUIL_IMPORTANT = 0.4  # importance minimale d'un sujet « important » (docs/p4-contrat.md)
DEFAULT_SEUIL_MAJEUR = 0.7
NIVEAUX_VEILLE = ("tout", "important", "majeur")
DEFAULT_NIVEAU = "important"  # niveau retenu s'il n'y a aucun utilisateur
DEFAULT_NVD_BUDGET_S = 180.0  # durée maximale de l'enrichissement NVD d'un passage
DEFAULT_INTELLIGENCE_BUDGET_S = 600.0  # durée maximale d'un passage planifié de l'intelligence
DEFAULT_DIGEST_HEURE = 7  # heure de Paris à partir de laquelle le digest du jour part
DEFAULT_ANALYSE_BUDGET_S = 600.0  # durée maximale d'un passage planifié de l'analyse
# Cosinus bruts des e5 : 0,80 à 0,87 entre textes sans rapport. Sans recentrage, un seuil
# candidat plus bas enverrait presque tout au juge LLM (coût, latence).
MIN_CANDIDAT_BRUT = 0.7
LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
# Racine du dépôt (ou /app dans l'image) : worker/kalivigie_worker/config.py -> parents[2]
_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(ValueError):
    """Configuration invalide ou incomplète."""


@dataclass(frozen=True)
class Config:
    database_url: str
    migrations_dir: Path
    log_level: str = "INFO"
    miniflux_url: str | None = None
    miniflux_api_key: str | None = None
    miniflux_username: str | None = None
    miniflux_password: str | None = None
    packs_dir: Path = _ROOT / "packs"
    openrouter_api_key: str | None = None
    ntfy_url: str | None = None
    ntfy_token: str | None = None  # jeton d'accès ntfy, facultatif
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    smtp_password: str | None = None
    mail_from: str | None = None
    # Mots de passe des rôles créés par `init-base` ; absents : l'initialisation est ignorée
    app_db_password: str | None = None
    miniflux_db_password: str | None = None
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    embedding_cache: Path | None = None  # None : cache par défaut de Hugging Face
    seuil_similarite: float = DEFAULT_SEUIL
    centrer_corpus: bool = True
    seuil_candidat: float = DEFAULT_SEUIL_CANDIDAT
    seuil_auto: float = DEFAULT_SEUIL_AUTO
    juge_entites: bool = True
    llm_modele_juge: str = DEFAULT_MODELE_JUGE
    llm_modele_resume: str = DEFAULT_MODELE_RESUME
    llm_modele_fidelite: str = DEFAULT_MODELE_FIDELITE
    llm_modele_tri: str = DEFAULT_MODELE_TRI
    llm_modele_relecture: str = DEFAULT_MODELE_RELECTURE
    # Raisonnement par tâche : None = auto (coupé, repli si le modèle le refuse), True, False.
    llm_raisonnement_resume: bool | None = None
    llm_raisonnement_tri: bool | None = None
    llm_raisonnement_juge: bool | None = None
    llm_budget_mensuel_usd: float = DEFAULT_BUDGET_MENSUEL_USD
    resume_min_articles: int = DEFAULT_RESUME_MIN_ARTICLES
    analyse_budget_s: float = DEFAULT_ANALYSE_BUDGET_S
    seuil_important: float = DEFAULT_SEUIL_IMPORTANT
    seuil_majeur: float = DEFAULT_SEUIL_MAJEUR
    niveau_par_defaut: str = DEFAULT_NIVEAU
    intelligence_budget_s: float = DEFAULT_INTELLIGENCE_BUDGET_S
    nvd_api_key: str | None = None  # optionnelle : relève la limite NVD de 5 à 50 requêtes / 30 s
    nvd_budget_s: float = DEFAULT_NVD_BUDGET_S
    digest_heure: int = DEFAULT_DIGEST_HEURE
    origine_app: str | None = None  # adresse publique de l'app : liens des mails et des ntfy
    dev: bool = False  # KALIVIGIE_DEV=1 : autorise les commandes destructives (--reinitialiser)

    @property
    def init_base_configuree(self) -> bool:
        """Les deux mots de passe de rôles sont connus : `init-base` peut s'exécuter."""
        return bool(self.app_db_password and self.miniflux_db_password)

    def __repr__(self) -> str:
        return f"Config(database_url={mask_url(self.database_url)!r}, log_level={self.log_level!r})"


def _safe_url(url: str) -> str | None:
    """`scheme://hôte[:port]/base` reconstruit, ou None si l'URL est douteuse."""
    parts = urlsplit(url.strip())
    if parts.scheme not in {"postgresql", "postgres"} or not parts.hostname:
        return None
    if "@" in parts.path:  # mot de passe contenant « / » : l'analyse est faussée
        return None
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    if parts.port:
        host = f"{host}:{parts.port}"
    return f"{parts.scheme}://{host}{parts.path}"


def mask_url(url: str) -> str:
    """Forme loguable d'une URL de base : sans utilisateur, mot de passe ni requête.

    Renvoie `***` si l'analyse échoue ou si « password » apparaît hors de la partie
    reconstruite. Ne lève jamais.
    """
    try:
        safe = _safe_url(url)
    except ValueError:
        return "***"
    if safe is None or "password" in url.lower().replace(safe.lower(), ""):
        return "***"
    return safe


def _opt(env: Mapping[str, str], key: str) -> str | None:
    value = env.get(key, "").strip()
    return value or None


def _parse_port(raw: str | None) -> int | None:
    if raw is None:
        return None
    if not raw.isdigit() or not 0 < int(raw) < 65536:
        raise ConfigError("SMTP_PORT doit être un entier entre 1 et 65535")
    return int(raw)


def _log_level(env: Mapping[str, str]) -> str:
    level = (_opt(env, "LOG_LEVEL") or "INFO").upper()
    if level not in LOG_LEVELS:
        raise ConfigError(f"LOG_LEVEL invalide : {level}")
    return level


def _seuil(
    env: Mapping[str, str], key: str = "SEUIL_SIMILARITE", defaut: float = DEFAULT_SEUIL
) -> float:
    raw = _opt(env, key)
    if raw is None:
        return defaut
    try:
        seuil = float(raw)
    except ValueError:
        seuil = float("nan")
    if not 0.0 <= seuil <= 1.0:  # faux aussi pour NaN
        raise ConfigError(f"{key} doit être un nombre entre 0 et 1")
    return seuil


def _nombre(env: Mapping[str, str], key: str, defaut: float, *, strict: bool) -> float:
    """Nombre fini : positif ou nul, ou strictement positif si `strict`."""
    raw = _opt(env, key)
    if raw is None:
        return defaut
    try:
        valeur = float(raw)
    except ValueError:
        valeur = float("nan")
    if not math.isfinite(valeur) or valeur < 0 or (strict and valeur == 0):
        raise ConfigError(
            f"{key} doit être un nombre {'strictement positif' if strict else 'positif ou nul'}"
        )
    return valeur


def _entier_min(env: Mapping[str, str], key: str, defaut: int, minimum: int) -> int:
    """Entier décimal >= `minimum` ; absent ou vide : `defaut`."""
    raw = _opt(env, key)
    if raw is None:
        return defaut
    if not raw.isascii() or not raw.isdigit() or int(raw) < minimum:
        raise ConfigError(f"{key} doit être un entier supérieur ou égal à {minimum}")
    return int(raw)


def _booleen(env: Mapping[str, str], key: str, defaut: bool) -> bool:
    raw = _opt(env, key)
    if raw is None:
        return defaut
    if raw.lower() not in {"0", "1", "true", "false"}:
        raise ConfigError(f"{key} doit valoir 0, 1, true ou false")
    return raw.lower() in {"1", "true"}


def _raisonnement(env: Mapping[str, str], key: str) -> bool | None:
    """`auto` (défaut) : None ; `oui` : True (le modèle raisonne) ; `non` : False (coupé)."""
    raw = (_opt(env, key) or "auto").lower()
    valeurs = {"auto": None, "oui": True, "non": False}
    if raw not in valeurs:
        raise ConfigError(f"{key} doit valoir auto, oui ou non")
    return valeurs[raw]


def _migrations_dir(env: Mapping[str, str]) -> Path:
    raw = _opt(env, "MIGRATIONS_DIR")
    return Path(raw) if raw else _ROOT / "db" / "migrations"


def _packs_dir(env: Mapping[str, str]) -> Path:
    raw = _opt(env, "PACKS_DIR")
    return Path(raw) if raw else _ROOT / "packs"


def _analyse(env: Mapping[str, str]) -> dict[str, Any]:
    """Réglages de l'analyse ; les seuils doivent vérifier candidat <= similarité <= auto."""
    centrer = _booleen(env, "CENTRER_CORPUS", True)
    similarite = _seuil(env)
    candidat = _seuil(env, "SEUIL_CANDIDAT", DEFAULT_SEUIL_CANDIDAT)
    auto = _seuil(env, "SEUIL_AUTO", DEFAULT_SEUIL_AUTO)
    if not candidat <= similarite <= auto:
        raise ConfigError(
            "il faut SEUIL_CANDIDAT <= SEUIL_SIMILARITE <= SEUIL_AUTO "
            f"({candidat:g}, {similarite:g}, {auto:g})"
        )
    if not centrer and candidat < MIN_CANDIDAT_BRUT:
        raise ConfigError(
            f"CENTRER_CORPUS=0 exige SEUIL_CANDIDAT >= {MIN_CANDIDAT_BRUT:g} (cosinus bruts "
            f"tassés vers le haut : {candidat:g} enverrait presque tout au juge)"
        )
    return {
        "centrer_corpus": centrer,
        "seuil_similarite": similarite,
        "seuil_candidat": candidat,
        "seuil_auto": auto,
        "juge_entites": _booleen(env, "JUGE_ENTITES", True),
        "analyse_budget_s": _nombre(
            env, "ANALYSE_BUDGET_SECONDES", DEFAULT_ANALYSE_BUDGET_S, strict=True
        ),
    }


def _famille(modele: str) -> str:
    """Famille d'un modèle OpenRouter : le préfixe avant « / »."""
    return modele.split("/", 1)[0].strip().lower()


def _llm(env: Mapping[str, str]) -> dict[str, Any]:
    budget = _nombre(env, "LLM_BUDGET_MENSUEL_USD", DEFAULT_BUDGET_MENSUEL_USD, strict=False)
    resume = _opt(env, "LLM_MODELE_RESUME") or DEFAULT_MODELE_RESUME
    relecture = _opt(env, "LLM_MODELE_RELECTURE") or DEFAULT_MODELE_RELECTURE
    if _famille(relecture) == _famille(resume):
        raise ConfigError(
            "LLM_MODELE_RELECTURE doit être d'une autre famille que LLM_MODELE_RESUME "
            f"(« {_famille(resume)}/ » des deux côtés)"
        )
    return {
        "openrouter_api_key": _opt(env, "OPENROUTER_API_KEY"),
        "llm_modele_juge": _opt(env, "LLM_MODELE_JUGE") or DEFAULT_MODELE_JUGE,
        "llm_modele_resume": resume,
        "llm_modele_fidelite": _opt(env, "LLM_MODELE_FIDELITE") or DEFAULT_MODELE_FIDELITE,
        "llm_modele_tri": _opt(env, "LLM_MODELE_TRI") or DEFAULT_MODELE_TRI,
        "llm_modele_relecture": relecture,
        "llm_raisonnement_resume": _raisonnement(env, "LLM_RAISONNEMENT_RESUME"),
        "llm_raisonnement_tri": _raisonnement(env, "LLM_RAISONNEMENT_TRI"),
        "llm_raisonnement_juge": _raisonnement(env, "LLM_RAISONNEMENT_JUGE"),
        "llm_budget_mensuel_usd": budget,
        "resume_min_articles": _entier_min(
            env, "RESUME_MIN_ARTICLES", DEFAULT_RESUME_MIN_ARTICLES, 1
        ),
    }


def _niveau(env: Mapping[str, str]) -> str:
    niveau = (_opt(env, "NIVEAU_PAR_DEFAUT") or DEFAULT_NIVEAU).lower()
    if niveau not in NIVEAUX_VEILLE:
        raise ConfigError(f"NIVEAU_PAR_DEFAUT doit valoir {', '.join(NIVEAUX_VEILLE)}")
    return niveau


def _intelligence(env: Mapping[str, str]) -> dict[str, Any]:
    """Réglages de l'intelligence ; les seuils doivent vérifier important <= majeur."""
    important = _seuil(env, "SEUIL_IMPORTANT", DEFAULT_SEUIL_IMPORTANT)
    majeur = _seuil(env, "SEUIL_MAJEUR", DEFAULT_SEUIL_MAJEUR)
    if important > majeur:
        raise ConfigError(f"il faut SEUIL_IMPORTANT <= SEUIL_MAJEUR ({important:g}, {majeur:g})")
    return {
        "seuil_important": important,
        "seuil_majeur": majeur,
        "niveau_par_defaut": _niveau(env),
        "intelligence_budget_s": _nombre(
            env, "INTELLIGENCE_BUDGET_SECONDES", DEFAULT_INTELLIGENCE_BUDGET_S, strict=True
        ),
        "nvd_api_key": _opt(env, "NVD_API_KEY"),
        "nvd_budget_s": _nombre(env, "NVD_BUDGET_SECONDES", DEFAULT_NVD_BUDGET_S, strict=True),
    }


def _url_http(env: Mapping[str, str], key: str) -> str | None:
    """URL http(s) sans identifiants ni requête, sans « / » final ; None si absente."""
    raw = _opt(env, key)
    if raw is None:
        return None
    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username:
        raise ConfigError(f"{key} doit être une URL http(s) sans identifiants")
    if parts.query or parts.fragment:
        raise ConfigError(f"{key} ne doit contenir ni requête ni fragment")
    return raw.rstrip("/")


def _heure(env: Mapping[str, str]) -> int:
    raw = _opt(env, "DIGEST_HEURE")
    if raw is None:
        return DEFAULT_DIGEST_HEURE
    if not raw.isascii() or not raw.isdigit() or not 0 <= int(raw) <= 23:
        raise ConfigError("DIGEST_HEURE doit être un entier entre 0 et 23 (heure de Paris)")
    return int(raw)


def _notifications(env: Mapping[str, str]) -> dict[str, Any]:
    return {
        "ntfy_url": _url_http(env, "NTFY_URL"),
        "ntfy_token": _opt(env, "NTFY_TOKEN"),
        "digest_heure": _heure(env),
        "origine_app": _url_http(env, "ORIGINE_APP"),
        "smtp_host": _opt(env, "SMTP_HOST"),
        "smtp_port": _parse_port(_opt(env, "SMTP_PORT")),
        "smtp_user": _opt(env, "SMTP_USER"),
        "smtp_password": _opt(env, "SMTP_PASSWORD"),
        "mail_from": _opt(env, "MAIL_FROM"),
    }


def _roles_base(env: Mapping[str, str]) -> dict[str, Any]:
    return {
        "app_db_password": _opt(env, "APP_DB_PASSWORD"),
        "miniflux_db_password": _opt(env, "MINIFLUX_DB_PASSWORD"),
    }


def _miniflux(env: Mapping[str, str]) -> dict[str, Any]:
    return {
        "miniflux_url": _opt(env, "MINIFLUX_URL"),
        "miniflux_api_key": _opt(env, "MINIFLUX_API_KEY"),
        "miniflux_username": _opt(env, "MINIFLUX_USERNAME"),
        "miniflux_password": _opt(env, "MINIFLUX_PASSWORD"),
    }


def load_config(env: Mapping[str, str] | None = None) -> Config:
    """Construit la configuration ; seule DATABASE_URL est obligatoire."""
    env = os.environ if env is None else env
    database_url = _opt(env, "DATABASE_URL")
    if database_url is None:
        raise ConfigError("DATABASE_URL est obligatoire")
    cache = _opt(env, "EMBEDDING_CACHE")
    return Config(
        database_url=database_url,
        migrations_dir=_migrations_dir(env),
        log_level=_log_level(env),
        packs_dir=_packs_dir(env),
        embedding_model=_opt(env, "EMBEDDING_MODEL") or DEFAULT_EMBEDDING_MODEL,
        embedding_cache=Path(cache) if cache else None,
        dev=_booleen(env, "KALIVIGIE_DEV", False),
        **_miniflux(env),
        **_roles_base(env),
        **_notifications(env),
        **_llm(env),
        **_analyse(env),
        **_intelligence(env),
    )
