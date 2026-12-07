"""CLI : python -m kalivigie_worker migrate | check | run."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

import psycopg

from . import migrations
from .config import Config, ConfigError, load_config, mask_url
from .db import connect
from .scheduler import Scheduler, install_signal_handlers

log = logging.getLogger("kalivigie_worker")
HEARTBEAT_INTERVAL = 60.0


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


def cmd_run(config: Config) -> int:
    scheduler = Scheduler()
    install_signal_handlers(scheduler)  # avant migrate : arrêt propre
    cmd_migrate(config)
    if scheduler.stopped:
        log.info("arrêt demandé pendant la migration, planificateur non démarré")
        return 0
    scheduler.register("heartbeat", HEARTBEAT_INTERVAL, lambda: log.info("heartbeat"))
    log.info("worker démarré (base : %s)", mask_url(config.database_url))
    scheduler.run()
    return 0


COMMANDS = {"migrate": cmd_migrate, "check": cmd_check, "run": cmd_run}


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
    except (psycopg.Error, migrations.MigrationError) as exc:
        log.error("échec : %s", exc)
    return 1


if __name__ == "__main__":
    sys.exit(main())
