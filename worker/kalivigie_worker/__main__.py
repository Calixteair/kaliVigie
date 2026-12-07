"""CLI : python -m kalivigie_worker migrate | check | sync | ingest | connectors | run."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

import psycopg

from . import migrations
from .config import Config, ConfigError, load_config, mask_url
from .connectors.runner import run_connectors
from .db import connect
from .ingest import ingest_miniflux
from .miniflux import MinifluxClient, MinifluxError
from .packs import PackError, load_packs
from .scheduler import Scheduler, install_signal_handlers
from .sync import sync_packs

log = logging.getLogger("kalivigie_worker")
HEARTBEAT_INTERVAL = 60.0
SYNC_INTERVAL = 3600.0
INGEST_INTERVAL = 900.0
CONNECTORS_INTERVAL = 3600.0


def cmd_migrate(config: Config) -> int:
    with connect(config.database_url) as conn:
        applied = migrations.migrate(conn, config.migrations_dir)
    log.info("migrations appliquées : %d", len(applied))
    return 0


def cmd_check(config: Config) -> int:
    with connect(config.database_url) as conn:
        waiting = migrations.pending(conn, config.migrations_dir)
    if waiting:
        log.error("migrations en attente : %s", ", ".join(p.stem for p in waiting))
        return 1
    return 0


@contextmanager
def miniflux_client(config: Config) -> Iterator[MinifluxClient | None]:
    """Client Miniflux, ou None si l'adresse ou les identifiants ne sont pas configurés."""
    has_login = config.miniflux_api_key or (config.miniflux_username and config.miniflux_password)
    if not config.miniflux_url or not has_login:
        yield None
        return
    with MinifluxClient(
        config.miniflux_url,
        api_key=config.miniflux_api_key,
        username=config.miniflux_username,
        password=config.miniflux_password,
    ) as client:
        yield client


def cmd_sync(config: Config) -> int:
    """Packs YAML vers la base, puis vers Miniflux s'il est configuré."""
    packs = load_packs(config.packs_dir)
    with miniflux_client(config) as client, connect(config.database_url) as conn:
        if client is None:
            log.info("Miniflux non configuré : synchronisation de la base seulement")
        report = sync_packs(conn, packs, client)
    return 1 if report.erreurs else 0


def cmd_ingest(config: Config) -> int:
    """Entrées Miniflux vers la table articles."""
    with miniflux_client(config) as client, connect(config.database_url) as conn:
        if client is None:
            log.error("Miniflux non configuré (MINIFLUX_URL et clé d'API ou identifiants)")
            return 1
        ingest_miniflux(conn, client)
    return 0


def cmd_connectors(config: Config) -> int:
    """Connecteurs (CISA KEV, EUR-Lex, JORF) vers la table articles."""
    packs = load_packs(config.packs_dir)
    with connect(config.database_url) as conn:
        report = run_connectors(conn, packs)
    return 1 if report.erreurs else 0


def _sync_task(config: Config) -> None:
    cmd_sync(config)


def _ingest_task(config: Config) -> None:
    with miniflux_client(config) as client:
        if client is None:
            log.info("ingestion ignorée : Miniflux non configuré")
            return
        with connect(config.database_url) as conn:
            ingest_miniflux(conn, client)


def _connectors_task(config: Config) -> None:
    cmd_connectors(config)


def cmd_run(config: Config) -> int:
    scheduler = Scheduler()
    install_signal_handlers(scheduler)  # avant migrate : arrêt propre
    cmd_migrate(config)
    if scheduler.stopped:
        log.info("arrêt demandé pendant la migration, planificateur non démarré")
        return 0
    scheduler.register("sync_packs", SYNC_INTERVAL, lambda: _sync_task(config))
    # Après sync_packs (même tour au démarrage) : les sources connecteur existent alors en base
    scheduler.register("connectors", CONNECTORS_INTERVAL, lambda: _connectors_task(config))
    scheduler.register("ingest_miniflux", INGEST_INTERVAL, lambda: _ingest_task(config))
    scheduler.register("heartbeat", HEARTBEAT_INTERVAL, lambda: log.info("heartbeat"))
    log.info("worker démarré (base : %s)", mask_url(config.database_url))
    scheduler.run()
    return 0


COMMANDS = {
    "migrate": cmd_migrate,
    "check": cmd_check,
    "sync": cmd_sync,
    "ingest": cmd_ingest,
    "connectors": cmd_connectors,
    "run": cmd_run,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kalivigie_worker")
    parser.add_argument("command", choices=sorted(COMMANDS))
    args = parser.parse_args(argv)
    logging.basicConfig(
        level="INFO", format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr
    )
    try:
        config = load_config()
        logging.getLogger().setLevel(config.log_level)
        return COMMANDS[args.command](config)
    except ConfigError as exc:
        log.error("configuration : %s", exc)
    except (psycopg.Error, migrations.MigrationError, PackError, MinifluxError) as exc:
        log.error("échec : %s", exc)
    return 1


if __name__ == "__main__":
    sys.exit(main())
