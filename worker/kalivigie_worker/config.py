"""Configuration du worker, lue depuis les variables d'environnement."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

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
    ntfy_topic: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    smtp_password: str | None = None
    mail_from: str | None = None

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


def _migrations_dir(env: Mapping[str, str]) -> Path:
    raw = _opt(env, "MIGRATIONS_DIR")
    return Path(raw) if raw else _ROOT / "db" / "migrations"


def _packs_dir(env: Mapping[str, str]) -> Path:
    raw = _opt(env, "PACKS_DIR")
    return Path(raw) if raw else _ROOT / "packs"


def load_config(env: Mapping[str, str] | None = None) -> Config:
    """Construit la configuration ; seule DATABASE_URL est obligatoire."""
    env = os.environ if env is None else env
    database_url = _opt(env, "DATABASE_URL")
    if database_url is None:
        raise ConfigError("DATABASE_URL est obligatoire")
    return Config(
        database_url=database_url,
        migrations_dir=_migrations_dir(env),
        log_level=_log_level(env),
        miniflux_url=_opt(env, "MINIFLUX_URL"),
        miniflux_api_key=_opt(env, "MINIFLUX_API_KEY"),
        miniflux_username=_opt(env, "MINIFLUX_USERNAME"),
        miniflux_password=_opt(env, "MINIFLUX_PASSWORD"),
        packs_dir=_packs_dir(env),
        openrouter_api_key=_opt(env, "OPENROUTER_API_KEY"),
        ntfy_url=_opt(env, "NTFY_URL"),
        ntfy_topic=_opt(env, "NTFY_TOPIC"),
        smtp_host=_opt(env, "SMTP_HOST"),
        smtp_port=_parse_port(_opt(env, "SMTP_PORT")),
        smtp_user=_opt(env, "SMTP_USER"),
        smtp_password=_opt(env, "SMTP_PASSWORD"),
        mail_from=_opt(env, "MAIL_FROM"),
    )
