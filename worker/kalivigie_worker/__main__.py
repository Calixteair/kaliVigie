"""CLI : python -m kalivigie_worker init-base | migrate | check | sync | ingest | connectors | ...

Suite : analyse | cve | intelligence | digest | inventaire lister|ajouter|retirer | run."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import psycopg

from . import initbase, migrations
from . import inventaire as inv
from .config import Config, ConfigError, load_config, mask_url
from .connectors.runner import run_connectors
from .cve import enrichir
from .db import connect
from .diffusion import alertes as diffusion_alertes
from .diffusion import digest as diffusion_digest
from .embeddings import Embedder, etiquette_modele
from .entites import Extracteur
from .ingest import ingest_miniflux
from .intelligence import RapportIntelligence, avec_budget, passer
from .juge import ArticleJuge, CandidatJuge, juger
from .llm import LlmClient
from .miniflux import MinifluxClient, MinifluxError
from .packs import PackError, load_packs
from .scheduler import Scheduler, install_signal_handlers
from .sujets import (
    Arbitrage,
    RegroupementReport,
    ReinitialisationRefusee,
    cumuler,
    mettre_en_sommeil,
    regrouper,
    reinitialiser,
    verrou_analyse,
)
from .sync import sync_packs

log = logging.getLogger("kalivigie_worker")
HEARTBEAT_INTERVAL = 60.0
SYNC_INTERVAL = 3600.0
INGEST_INTERVAL = 900.0
CONNECTORS_INTERVAL = 3600.0
ANALYSE_INTERVAL = 300.0
INTELLIGENCE_INTERVAL = 600.0
DIGEST_INTERVAL = 600.0  # l'heure d'envoi est contrôlée à chaque passage, pas par la période
SOMMEIL_INTERVAL = 3600.0
LOT_ANALYSE = 200
PLAFOND_ANALYSE = 2000  # articles par passage planifié

_embedders: dict[tuple[str, Path], Embedder] = {}


def cmd_init_base(config: Config) -> int:
    """Rôle applicatif, rôle et base de Miniflux (idempotent), avec la connexion propriétaire."""
    if not config.init_base_configuree:
        log.error("init-base exige APP_DB_PASSWORD et MINIFLUX_DB_PASSWORD")
        return 1
    with connect(config.database_url) as conn:
        initbase.initialiser(conn, config.app_db_password, config.miniflux_db_password)  # type: ignore[arg-type]
    return 0


def cmd_migrate(config: Config) -> int:
    with connect(config.database_url) as conn:
        applied = migrations.migrate(conn, config.migrations_dir)
    log.info("migrations appliquées : %d", len(applied))
    return 0


def cmd_check(config: Config) -> int:
    """Sain si l'initialisation de la base (quand configurée) et les migrations sont faites."""
    with connect(config.database_url) as conn:
        absents = initbase.manquants(conn) if config.init_base_configuree else []
        waiting = migrations.pending(conn, config.migrations_dir)
    if absents:
        log.error("initialisation de la base incomplète : %s", ", ".join(absents))
        return 1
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


def get_embedder(config: Config) -> Embedder:
    """Embedder partagé du processus ; le modèle ne se charge qu'au premier encodage."""
    cle = (config.embedding_model, config.embedding_cache)
    if cle not in _embedders:
        _embedders[cle] = Embedder(config.embedding_model, config.embedding_cache)
    return _embedders[cle]


@contextmanager
def creer_arbitrage(config: Config, journal: psycopg.Connection) -> Iterator[Arbitrage]:
    """Juge LLM du regroupement ; sans clé OpenRouter, pas de juge (repli sur le seuil local).

    `journal` : connexion en autocommit pour `llm_calls`, hors des transactions d'analyse.
    Le client HTTP est fermé à la sortie.
    """
    with LlmClient(journal, config.openrouter_api_key, config.llm_budget_mensuel_usd) as client:

        def juge(article: ArticleJuge, candidats: list[CandidatJuge]) -> int | None:
            return juger(client, article, candidats, config.llm_modele_juge)

        yield Arbitrage(
            juge if client.actif else None,
            config.seuil_candidat,
            config.seuil_auto,
            config.juge_entites,
            lambda: client.ferme,
        )


def _boucle_analyse(
    config: Config,
    conn: psycopg.Connection,
    journal: psycopg.Connection,
    limite: int,
    arret: Callable[[], bool],
) -> RegroupementReport:
    packs = load_packs(config.packs_dir)
    a_arreter = avec_budget(arret, config.analyse_budget_s)
    total = RegroupementReport()
    extracteur = Extracteur(packs)
    with creer_arbitrage(config, journal) as arbitrage:
        while (restant := limite - total.analyses - total.erreurs) > 0 and not a_arreter():
            lot = regrouper(
                conn,
                get_embedder(config),
                extracteur,
                packs,
                config.seuil_similarite,
                min(LOT_ANALYSE, restant),
                centrer=config.centrer_corpus,
                arbitrage=arbitrage,
                modele=etiquette_modele(config.embedding_model),
                arret=a_arreter,
            )
            cumuler(total, lot)
            if lot.analyses + lot.erreurs == 0:  # rien à analyser, ou tout pris ailleurs
                break
    return total


def analyser(
    config: Config, limite: int, arret: Callable[[], bool] = lambda: False
) -> RegroupementReport:
    """Lots de 200 jusqu'à épuisement, `limite` articles, arrêt demandé ou budget de temps.

    Un seul passage à la fois : sans le verrou consultatif, le passage est ignoré. Les échecs
    comptent dans la limite mais pas dans l'arrêt : un article empoisonné finit en `erreur`
    après quelques passages et ne bloque plus la file.
    """
    with (
        connect(config.database_url) as conn,
        connect(config.database_url) as journal,
        verrou_analyse(conn) as obtenu,
    ):
        if not obtenu:
            log.info("analyse déjà en cours dans un autre processus, passage ignoré")
            return RegroupementReport()
        return _boucle_analyse(config, conn, journal, limite, arret)


def cmd_analyse(config: Config, limite: int | None = None) -> int:
    """Embeddings, entités et regroupement des articles en attente."""
    report = analyser(config, limite or sys.maxsize)
    print(report)
    return 1 if report.erreurs else 0


def intelligence(
    config: Config, arret: Callable[[], bool] = lambda: False, limite: int = sys.maxsize
) -> RapportIntelligence:
    """Un passage d'intelligence : évolution, fiabilité, synthèse, relecture."""
    packs = load_packs(config.packs_dir)
    with connect(config.database_url) as conn:
        rapport = passer(conn, config, packs, arret, limite=limite)
        if not rapport.ignore:
            _alertes(conn, config)
        return rapport


def _alertes(conn: psycopg.Connection, config: Config) -> None:
    """Alertes des sujets devenus urgents ; une panne n'invalide pas le passage."""
    try:
        diffusion_alertes.alerter(conn, config)
    except psycopg.Error as exc:
        log.warning("alertes : échec (%s)", type(exc).__name__)


def cmd_intelligence(config: Config, limite: int | None = None) -> int:
    rapport = intelligence(config, limite=limite or sys.maxsize)
    print(rapport)
    return 1 if rapport.erreurs else 0


def cmd_cve(config: Config) -> int:
    """Scores CVSS (NVD) des CVE des sujets actifs."""
    with connect(config.database_url) as conn:
        rapport = enrichir(conn, config)
    print(rapport)
    return 1 if rapport.echecs else 0


def cmd_digest(
    config: Config,
    user: int | None = None,
    force: bool = False,
    apercu: bool = False,
    sortie: Path | None = None,
) -> int:
    """Digest du matin : envoie les digests dus, ou `--force --user ID`, ou `--apercu` (fichier)."""
    with connect(config.database_url) as conn:
        if apercu and user is not None:
            fichier = sortie or Path(f"digest-apercu-{user}.html")
            if diffusion_digest.apercu(conn, config, user, fichier) is None:
                print("digest vide : rien à écrire")
            else:
                print(f"aperçu écrit : {fichier}")
            return 0
        rapport = diffusion_digest.envoyer_digests(conn, config, user_id=user, force=force)
    print(rapport)
    return 1 if rapport.erreurs else 0


def _action_inventaire(
    conn: psycopg.Connection, action: str, produit: str | None, alias: Sequence[str] | None
) -> int:
    if action == "lister":
        for p in inv.charger(conn):
            print(p.nom + (f" (alias : {', '.join(p.alias)})" if p.alias else ""))
    elif action == "ajouter" and produit:
        nouveau = inv.ajouter(conn, produit, alias)
        print(f"{produit} {'ajouté' if nouveau else 'mis à jour'}")
    elif action == "retirer" and produit:
        if not inv.retirer(conn, produit):
            log.error("« %s » n'est pas dans l'inventaire", produit)
            return 1
        print(f"{produit} retiré")
    else:
        log.error("usage : inventaire lister | ajouter <produit> [--alias a,b] | retirer <produit>")
        return 2
    return 0


def cmd_inventaire(
    config: Config, action: str, produit: str | None = None, alias: Sequence[str] | None = None
) -> int:
    """Inventaire des produits suivis : lister, ajouter (avec alias) ou retirer un produit.

    `alias` None garde les alias d'un produit déjà présent ; une liste vide les vide.
    """
    try:
        with connect(config.database_url) as conn:
            return _action_inventaire(conn, action, produit, alias)
    except ValueError as exc:
        log.error("%s", exc)
        return 2


def cmd_reinitialiser(config: Config) -> int:
    """Dev seulement : vide les sujets, garde embeddings et entités, remet tout à analyser.

    Exige KALIVIGIE_DEV=1 (absent de la prod), des tables votes, feedback et notifications
    vides, et aucune analyse en cours.
    """
    if not config.dev:
        log.error("--reinitialiser est réservé au développement : définir KALIVIGIE_DEV=1")
        return 1
    try:
        with connect(config.database_url) as conn:
            nb = reinitialiser(conn)
    except ReinitialisationRefusee as exc:
        log.error("%s", exc)
        return 1
    log.info("regroupement réinitialisé : %d article(s) à ré-analyser", nb)
    return 0


def cmd_sommeil(config: Config) -> int:
    packs = load_packs(config.packs_dir)
    with connect(config.database_url) as conn:
        mettre_en_sommeil(conn, packs)
    return 0


def _analyse_task(config: Config, arret: Callable[[], bool]) -> None:
    analyser(config, PLAFOND_ANALYSE, arret)


def _intelligence_task(config: Config, arret: Callable[[], bool]) -> None:
    intelligence(config, arret)


def _digest_task(config: Config) -> None:
    with connect(config.database_url) as conn:
        diffusion_digest.envoyer_digests(conn, config)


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
    install_signal_handlers(scheduler)  # avant init-base et migrate : arrêt propre
    # Sans les deux mots de passe (worker lancé hors compose sur une base déjà prête) : ignorée
    if config.init_base_configuree:
        cmd_init_base(config)
    else:
        log.info("mots de passe des rôles absents : initialisation de la base ignorée")
    cmd_migrate(config)
    if scheduler.stopped:
        log.info("arrêt demandé pendant la migration, planificateur non démarré")
        return 0
    scheduler.register("sync_packs", SYNC_INTERVAL, lambda: _sync_task(config))
    # Après sync_packs (même tour au démarrage) : les sources connecteur existent alors en base
    scheduler.register("connectors", CONNECTORS_INTERVAL, lambda: _connectors_task(config))
    scheduler.register("ingest_miniflux", INGEST_INTERVAL, lambda: _ingest_task(config))
    scheduler.register(
        "analyse", ANALYSE_INTERVAL, lambda: _analyse_task(config, lambda: scheduler.stopped)
    )
    scheduler.register(
        "intelligence",
        INTELLIGENCE_INTERVAL,
        lambda: _intelligence_task(config, lambda: scheduler.stopped),
    )
    scheduler.register("digest", DIGEST_INTERVAL, lambda: _digest_task(config))
    scheduler.register("sommeil", SOMMEIL_INTERVAL, lambda: cmd_sommeil(config))
    scheduler.register("heartbeat", HEARTBEAT_INTERVAL, lambda: log.info("heartbeat"))
    log.info("worker démarré (base : %s)", mask_url(config.database_url))
    scheduler.run()
    return 0


COMMANDS = {
    "init-base": cmd_init_base,
    "migrate": cmd_migrate,
    "check": cmd_check,
    "sync": cmd_sync,
    "ingest": cmd_ingest,
    "connectors": cmd_connectors,
    "analyse": cmd_analyse,
    "intelligence": cmd_intelligence,
    "cve": cmd_cve,
    "digest": cmd_digest,  # prend en plus --user, --force, --apercu et --sortie
    "inventaire": cmd_inventaire,  # prend en plus l'action, le produit et les alias
    "run": cmd_run,
}


def _valider_digest(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.command != "digest":
        if args.user is not None or args.force or args.apercu or args.sortie:
            parser.error("--user, --force, --apercu et --sortie sont réservés à la commande digest")
    elif (
        ((args.force or args.apercu) and args.user is None)
        or (args.force and args.apercu)
        or (args.sortie and not args.apercu)
    ):
        parser.error("digest : --force et --apercu exigent --user ; --sortie exige --apercu")


def _valider_options(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.limite is not None and (
        args.command not in {"analyse", "intelligence"} or args.limite < 1
    ):
        parser.error("--limite est un entier positif réservé aux commandes analyse et intelligence")
    if (args.reinitialiser or args.oui) and args.command != "analyse":
        parser.error("--reinitialiser et --oui sont réservés à la commande analyse")
    _valider_digest(parser, args)
    if args.command != "inventaire" and (args.action or args.produit or args.alias is not None):
        parser.error("action, produit et --alias sont réservés à la commande inventaire")
    if args.command == "inventaire" and (
        args.action not in {"lister", "ajouter", "retirer"}
        or (args.action == "lister") == bool(args.produit)
        or (args.alias is not None and args.action != "ajouter")
    ):
        parser.error(
            "usage : inventaire lister | ajouter <produit> [--alias a,b] | retirer <produit>"
        )
    if args.reinitialiser and not args.oui:
        parser.error("--reinitialiser efface les sujets : confirmer avec --oui")
    if args.oui and not args.reinitialiser:
        parser.error("--oui ne s'utilise qu'avec --reinitialiser")


def _creer_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kalivigie_worker")
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("action", nargs="?", help="inventaire : lister, ajouter ou retirer")
    parser.add_argument("produit", nargs="?", help="inventaire : produit à ajouter ou retirer")
    parser.add_argument(
        "--alias",
        help="inventaire ajouter : autres noms du produit, séparés par des virgules (absent : "
        "garde les alias existants ; vide : les supprime)",
    )
    parser.add_argument(
        "--limite",
        type=int,
        help="analyse : articles analysés au plus ; intelligence : par étape, au plus N éléments "
        "menés à terme (articles triés, sujets évalués, résumés écrits ou vides, relectures "
        "faites ou écartées), les échecs ne comptant pas",
    )
    parser.add_argument(
        "--reinitialiser", action="store_true", help="analyse : vide les sujets (dev seulement)"
    )
    parser.add_argument("--oui", action="store_true", help="confirme --reinitialiser")
    parser.add_argument("--user", type=int, help="digest : un seul utilisateur (identifiant)")
    parser.add_argument(
        "--force", action="store_true", help="digest : envoie maintenant, sans attendre l'heure"
    )
    parser.add_argument(
        "--apercu",
        action="store_true",
        help="digest : écrit le HTML dans un fichier, n'envoie rien",
    )
    parser.add_argument("--sortie", type=Path, help="digest --apercu : fichier de sortie")
    return parser


def _executer(args: argparse.Namespace, config: Config) -> int:
    if args.reinitialiser:
        return cmd_reinitialiser(config)
    if args.command == "analyse":
        return cmd_analyse(config, args.limite)
    if args.command == "intelligence":
        return cmd_intelligence(config, args.limite)
    if args.command == "digest":
        return cmd_digest(config, args.user, args.force, args.apercu, args.sortie)
    if args.command == "inventaire":
        alias = None if args.alias is None else args.alias.split(",")
        return cmd_inventaire(config, args.action, args.produit, alias)
    return COMMANDS[args.command](config)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _creer_parser()
    args = parser.parse_args(argv)
    _valider_options(parser, args)
    logging.basicConfig(
        level="INFO", format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr
    )
    try:
        config = load_config()
        logging.getLogger().setLevel(config.log_level)
        return _executer(args, config)
    except ConfigError as exc:
        log.error("configuration : %s", exc)
    except (psycopg.Error, migrations.MigrationError, PackError, MinifluxError) as exc:
        log.error("échec : %s", exc)
    return 1


if __name__ == "__main__":
    sys.exit(main())
